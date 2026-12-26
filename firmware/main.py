# AquaPulse ESP32 program (MicroPython v1.29). Runs automatically at power-on
# when saved on the ESP32 as main.py. All settings are in config.py.
#
# Every CHECK_EVERY_S seconds:
#   1. read the 3 soil sensors (raw 0-4095 -> %) and the DHT11
#   2. send them to the server, get a decision for each plant
#   3. water the plants that need it, ONE AT A TIME:
#        valve open -> 0.5 s -> pump on -> water -> pump off -> 0.5 s -> valve closed
#   If WiFi or the server fails: water only clearly dry plants (offline backup)
#   and try the server again next time.
# The ESP32 enforces its own limits (20 s max, cooldown, daily max) whatever
# the server says. Relays are OFF at boot, after every error, and on exit.

import time
import json

try:
    import machine
except ImportError:        # running on a laptop for tests
    machine = None

import config

FW_VERSION = "aquapulse-1.0"
HARD_MAX_S = 20            # absolute cap, even if config says more


def cfg(name, default):
    return getattr(config, name, default)


def log(*parts):
    print("[%6ds]" % int(time.time() - _START), *parts)


_START = time.time()


# ---------------------------------------------------------------- relays
class Relays:
    """Valves 1-3 and the pump. OFF is set the moment this object is created."""

    def __init__(self):
        active_low = cfg("RELAY_ACTIVE_LOW", True)
        self.on_value = 0 if active_low else 1
        self.off_value = 1 if active_low else 0
        self.test_mode = cfg("TEST_MODE", True)
        self.pins = {}
        names = ["valve1", "valve2", "valve3", "pump"]
        numbers = list(cfg("VALVE_PINS", [16, 17, 18])) + [cfg("PUMP_PIN", 19)]
        for name, num in zip(names, numbers):
            # value= sets the OFF level before the pin starts driving the relay
            self.pins[name] = machine.Pin(num, machine.Pin.OUT, value=self.off_value)
        self.state = {name: False for name in names}

    def set(self, name, on):
        if on and self.test_mode:
            log("TEST_MODE: would switch ON", name)
            return
        self.pins[name].value(self.on_value if on else self.off_value)
        self.state[name] = bool(on)

    def all_off(self):
        for name, pin in self.pins.items():
            try:
                pin.value(self.off_value)
            except Exception:
                pass
            self.state[name] = False


# ---------------------------------------------------------------- sensors
def raw_to_percent(raw, dry, wet):
    if dry == wet:
        return None
    pct = (dry - raw) * 100.0 / (dry - wet)
    return max(0.0, min(100.0, round(pct, 1)))


def is_fault(raw):
    return raw is None or raw >= cfg("FAULT_HIGH", 4090) or raw <= cfg("FAULT_LOW", 20)


class Sensors:
    def __init__(self):
        self.adcs = []
        for p in cfg("SOIL_PINS", [34, 35, 32]):
            adc = machine.ADC(machine.Pin(p))
            adc.atten(machine.ADC.ATTN_11DB)      # full 0-3.3 V range
            self.adcs.append(adc)
        import dht
        pin = machine.Pin(cfg("DHT_PIN", 4))
        self.dht = dht.DHT22(pin) if cfg("DHT_TYPE", "DHT11") == "DHT22" else dht.DHT11(pin)

    def soil_raw(self, i):
        samples = []
        for _ in range(9):
            samples.append(self.adcs[i].read())
            time.sleep(0.01)
        samples.sort()
        return samples[4]                          # median ignores spikes

    def read(self):
        dry = cfg("DRY_RAW", [3500] * 3)
        wet = cfg("WET_RAW", [1400] * 3)
        raw, pct, fault = [], [], []
        for i in range(len(self.adcs)):
            try:
                r = self.soil_raw(i)
            except Exception as e:
                log("soil", i + 1, "read error:", e)
                r = None
            bad = is_fault(r)
            raw.append(r)
            fault.append(bad)
            pct.append(None if bad else raw_to_percent(r, dry[i], wet[i]))
        temp = hum = None
        for _ in range(3):                          # DHT11 sometimes fails once
            try:
                self.dht.measure()
                temp, hum = self.dht.temperature(), self.dht.humidity()
                break
            except Exception:
                time.sleep(1)
        return {"raw": raw, "soil": pct, "fault": fault, "temperature": temp, "humidity": hum}


# ---------------------------------------------------------------- safety
class Safety:
    """Limits the ESP32 applies to every watering, whatever the server says."""

    def __init__(self):
        self.last = {}        # zone -> time of last watering
        self.history = {}     # zone -> list of times in the last 24 h

    def check(self, zone, seconds, source, fault):
        """Returns (allowed, seconds, reason)."""
        now = time.time()
        try:
            seconds = int(seconds)
        except Exception:
            return False, 0, "bad seconds value"
        seconds = min(seconds, cfg("MAX_WATER_S", 20), HARD_MAX_S)
        if seconds <= 0:
            return False, 0, "0 seconds"
        if fault and source != "manual":
            return False, 0, "sensor fault - not watering automatically"
        gap = cfg("MANUAL_COOLDOWN_S", 60) if source == "manual" else cfg("COOLDOWN_S", 600)
        last = self.last.get(zone)
        if last is not None and now - last < gap:
            return False, 0, "cooldown (%ds left)" % int(gap - (now - last))
        recent = [t for t in self.history.get(zone, []) if now - t < 86400]
        self.history[zone] = recent
        if len(recent) >= cfg("MAX_WATERINGS_PER_DAY", 6):
            return False, 0, "daily limit reached"
        return True, seconds, "ok"

    def record(self, zone):
        now = time.time()
        self.last[zone] = now
        self.history.setdefault(zone, []).append(now)


# ---------------------------------------------------------------- watering
def wait(seconds, feed):
    end = time.time() + seconds
    while time.time() < end:
        feed()
        time.sleep(min(1, max(0, end - time.time())))
    feed()


def water_zone(relays, zone, seconds, feed):
    """Waters one plant. Pump always stops, and the valve always closes, even on error."""
    valve = "valve%d" % zone
    log("WATER plant", zone, "for", seconds, "s", "(TEST_MODE: no relays)" if relays.test_mode else "")
    try:
        relays.set(valve, True)
        time.sleep(0.5)
        relays.set("pump", True)
        wait(0 if relays.test_mode else seconds, feed)
    finally:
        try:
            relays.set("pump", False)
            time.sleep(0.5)
        finally:
            relays.set(valve, False)


def plan_from_server(data):
    """Turns the server reply into a list of (zone, seconds, source). Manual wins over auto."""
    plan = {}
    for z in data.get("zones", []):
        if isinstance(z, dict) and z.get("water") and z.get("id") in (1, 2, 3):
            plan[z["id"]] = (z["id"], z.get("seconds", 0), "auto")
    for m in data.get("manual", []) or []:
        if isinstance(m, dict) and m.get("zone") in (1, 2, 3):
            plan[m["zone"]] = (m["zone"], m.get("seconds", 0), "manual")
    return [plan[k] for k in sorted(plan)]


def plan_offline(reading):
    plan = []
    for i, pct in enumerate(reading["soil"]):
        if not reading["fault"][i] and pct is not None and pct < cfg("OFFLINE_DRY_BELOW", 20):
            plan.append((i + 1, cfg("OFFLINE_WATER_S", 8), "offline"))
    return plan


# ---------------------------------------------------------------- network
_wlan = None


def wifi_connect(feed, timeout_s=10):
    global _wlan
    import network
    if _wlan is None:
        _wlan = network.WLAN(network.STA_IF)
        _wlan.active(True)
    if _wlan.isconnected():
        return True
    log("WiFi: connecting to", cfg("WIFI_SSID", ""))
    try:
        _wlan.connect(cfg("WIFI_SSID", ""), cfg("WIFI_PASSWORD", ""))
    except Exception as e:
        log("WiFi error:", e)
        return False
    end = time.time() + timeout_s
    while time.time() < end:
        if _wlan.isconnected():
            log("WiFi: connected", _wlan.ifconfig()[0])
            return True
        feed()
        time.sleep(0.5)
    log("WiFi: not connected (will retry)")
    return False


def post_reading(payload):
    try:
        import requests
    except ImportError:
        import urequests as requests
    r = requests.post(cfg("SERVER_URL", ""), data=json.dumps(payload),
                      headers={"Content-Type": "application/json", "x-device-key": cfg("DEVICE_KEY", "")},
                      timeout=cfg("HTTP_TIMEOUT_S", 10))
    try:
        if r.status_code != 200:
            raise OSError("server HTTP %d" % r.status_code)
        data = r.json()
    finally:
        r.close()
    if not isinstance(data, dict) or not data.get("ok") or not isinstance(data.get("zones"), list):
        raise ValueError("unexpected server reply")
    return data


# ---------------------------------------------------------------- one cycle
class Device:
    def __init__(self):
        self.relays = Relays()          # FIRST: everything OFF
        self.sensors = Sensors()
        self.safety = Safety()
        self.actions = []               # waterings to report next time
        self.next_check = cfg("CHECK_EVERY_S", 60)
        self.wdt = None
        if cfg("USE_WATCHDOG", True) and not cfg("TEST_MODE", True) and machine is not None:
            try:
                self.wdt = machine.WDT(timeout=120000)
            except Exception as e:
                log("watchdog not started:", e)

    def feed(self):
        if self.wdt:
            self.wdt.feed()

    def cycle(self):
        reading = self.sensors.read()
        log("soil %:", reading["soil"], "raw:", reading["raw"], "temp:", reading["temperature"],
            "hum:", reading["humidity"])
        for i, bad in enumerate(reading["fault"]):
            if bad:
                log("CHECK SENSOR plant", i + 1, "raw", reading["raw"][i])

        payload = {"soil": reading["soil"], "raw": reading["raw"], "temperature": reading["temperature"],
                   "humidity": reading["humidity"], "actions": self.actions,
                   "test_mode": cfg("TEST_MODE", True), "fw": FW_VERSION}
        plan, online = [], False
        if wifi_connect(self.feed):
            try:
                data = post_reading(payload)
                online = True
                self.actions = []
                for z in data["zones"]:
                    log("server plant", z.get("id"), z.get("rule"), "-", z.get("reason"))
                plan = plan_from_server(data)
                n = data.get("nextCheckSeconds")
                if isinstance(n, (int, float)) and 15 <= n <= 3600:
                    self.next_check = int(n)
            except Exception as e:
                log("server error:", e)
        if not online:
            plan = plan_offline(reading)
            log("OFFLINE backup plan:", plan if plan else "nothing to water")

        for zone, seconds, source in plan:          # one plant at a time
            ok, secs, why = self.safety.check(zone, seconds, source, reading["fault"][zone - 1])
            if not ok:
                log("skip plant", zone, "(" + source + "):", why)
                continue
            water_zone(self.relays, zone, secs, self.feed)
            self.safety.record(zone)
            self.actions.append({"zone": zone, "seconds": secs, "source": source})
            self.actions = self.actions[-10:]
            wait(1, self.feed)

    def run_forever(self):
        log("AquaPulse", FW_VERSION, "TEST_MODE =", cfg("TEST_MODE", True))
        try:
            while True:
                try:
                    self.cycle()
                except Exception as e:
                    self.relays.all_off()
                    log("ERROR in cycle (relays OFF):", e)
                wait(self.next_check, self.feed)
        finally:
            self.relays.all_off()
            log("stopped - all relays OFF")


def main():
    Device().run_forever()


if __name__ == "__main__":
    main()
