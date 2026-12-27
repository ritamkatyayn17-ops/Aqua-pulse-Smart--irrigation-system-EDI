"""Tests firmware/main.py on a laptop with fake hardware.  Run: python3 tests/firmware_test.py

Fake modules stand in for MicroPython's machine, dht, network and requests.
A fake clock makes the 10-minute cooldowns instant.
"""
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------- fake hardware
EVENTS = []          # (time, pin, value) for every relay pin change
ADC_VALUES = {}      # pin -> raw value
DHT_VALUES = {"t": 30, "h": 55, "fail": False}


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def time(self):
        return self.now

    def sleep(self, s):
        self.now += s


CLOCK = FakeClock()


class Pin:
    OUT = 1
    IN = 0

    def __init__(self, num, mode=None, value=None):
        self.num = num
        self._v = None
        if value is not None:
            self.value(value)

    def value(self, v=None):
        if v is None:
            return self._v
        if getattr(Pin, "explode_on", None) == (self.num, v):
            raise OSError("simulated pin failure")
        self._v = v
        EVENTS.append((CLOCK.now, self.num, v))


class ADC:
    ATTN_11DB = 3

    def __init__(self, pin):
        self.pin = pin.num

    def atten(self, a):
        pass

    def read(self):
        return ADC_VALUES.get(self.pin, 2000)


class WDT:
    def __init__(self, timeout):
        self.fed = 0

    def feed(self):
        self.fed += 1


machine = types.ModuleType("machine")
machine.Pin, machine.ADC, machine.WDT = Pin, ADC, WDT


class _DHT:
    def __init__(self, pin):
        pass

    def measure(self):
        if DHT_VALUES["fail"]:
            raise OSError("dht timeout")

    def temperature(self):
        return DHT_VALUES["t"]

    def humidity(self):
        return DHT_VALUES["h"]


dht = types.ModuleType("dht")
dht.DHT11 = dht.DHT22 = _DHT

NET = {"connected": True}


class WLAN:
    def __init__(self, mode):
        pass

    def active(self, a):
        pass

    def isconnected(self):
        return NET["connected"]

    def connect(self, s, p):
        pass

    def ifconfig(self):
        return ("192.168.1.50",)


network = types.ModuleType("network")
network.WLAN, network.STA_IF = WLAN, 0

SERVER = {"reply": None, "error": None, "posts": []}


class Response:
    def __init__(self, data, status=200):
        self.status_code = status
        self._d = data

    def json(self):
        if isinstance(self._d, Exception):
            raise self._d
        return self._d

    def close(self):
        pass


def _post(url, data=None, headers=None, timeout=None):
    import json
    SERVER["posts"].append({"url": url, "body": json.loads(data), "headers": headers, "timeout": timeout})
    if SERVER["error"]:
        raise SERVER["error"]
    return SERVER["reply"]


requests = types.ModuleType("requests")
requests.post = _post

config = types.ModuleType("config")

for name, mod in [("machine", machine), ("dht", dht), ("network", network), ("requests", requests),
                  ("config", config)]:
    sys.modules[name] = mod

sys.path.insert(0, os.path.join(ROOT, "firmware"))
import main  # noqa: E402

main.time.time = CLOCK.time
main.time.sleep = CLOCK.sleep

VALVES, PUMP = [16, 17, 18], 19
ON, OFF = 0, 1   # active-LOW


def reset(**overrides):
    for k in list(vars(config)):
        if k.isupper():
            delattr(config, k)
    base = dict(TEST_MODE=False, WIFI_SSID="x", WIFI_PASSWORD="y", SERVER_URL="https://example.test/api/reading",
                DEVICE_KEY="k123", SOIL_PINS=[34, 35, 32], DHT_PIN=4, DHT_TYPE="DHT11", VALVE_PINS=VALVES,
                PUMP_PIN=PUMP, RELAY_ACTIVE_LOW=True, DRY_RAW=[3500] * 3, WET_RAW=[1400] * 3,
                FAULT_HIGH=4090, FAULT_LOW=20, MAX_WATER_S=20, COOLDOWN_S=600, MANUAL_COOLDOWN_S=60,
                MAX_WATERINGS_PER_DAY=6, OFFLINE_DRY_BELOW=20, OFFLINE_WATER_S=8, CHECK_EVERY_S=60,
                USE_WATCHDOG=True)
    base.update(overrides)
    for k, v in base.items():
        setattr(config, k, v)
    EVENTS.clear()
    ADC_VALUES.clear()
    ADC_VALUES.update({34: 2450, 35: 2450, 32: 2450})   # 50% everywhere
    DHT_VALUES.update(t=30, h=55, fail=False)
    NET["connected"] = True
    SERVER.update(reply=None, error=None, posts=[])
    Pin.explode_on = None
    main._wlan = None


def reply(zones_water=(), seconds=15, manual=()):
    zones = [{"id": i, "water": i in zones_water, "seconds": seconds if i in zones_water else 0,
              "rule": "R5" if i in zones_water else "R7", "reason": "test"} for i in (1, 2, 3)]
    return Response({"ok": True, "zones": zones, "manual": list(manual), "nextCheckSeconds": 60})


def relay_on_periods(pin):
    """List of (start, end) times the pin was ON."""
    periods, start = [], None
    for t, p, v in EVENTS:
        if p != pin:
            continue
        if v == ON and start is None:
            start = t
        elif v == OFF and start is not None:
            periods.append((start, t))
            start = None
    if start is not None:
        periods.append((start, None))
    return periods


def ever_on(pin):
    return any(p == pin and v == ON for _, p, v in EVENTS)


class FirmwareTests(unittest.TestCase):
    def test_relays_off_at_boot(self):
        reset()
        main.Relays()
        for pin in VALVES + [PUMP]:
            first = [v for _, p, v in EVENTS if p == pin][0]
            self.assertEqual(first, OFF, "pin %d must start OFF" % pin)

    def test_raw_to_percent_and_faults(self):
        reset()
        self.assertEqual(main.raw_to_percent(3500, 3500, 1400), 0.0)
        self.assertEqual(main.raw_to_percent(1400, 3500, 1400), 100.0)
        self.assertEqual(main.raw_to_percent(2450, 3500, 1400), 50.0)
        self.assertEqual(main.raw_to_percent(1000, 3500, 1400), 100.0)   # clamped
        for raw in (4095, 4090, 0, 20, None):
            self.assertTrue(main.is_fault(raw))
        self.assertFalse(main.is_fault(2000))

    def test_watering_order_and_time(self):
        reset()
        SERVER["reply"] = reply(zones_water=(2,), seconds=15)
        d = main.Device()
        d.cycle()
        valve = relay_on_periods(17)
        pump = relay_on_periods(PUMP)
        self.assertEqual(len(valve), 1)
        self.assertEqual(len(pump), 1)
        (v_on, v_off), (p_on, p_off) = valve[0], pump[0]
        self.assertAlmostEqual(p_on - v_on, 0.5)          # valve opens 0.5 s before pump
        self.assertAlmostEqual(p_off - p_on, 15)          # waters 15 s
        self.assertAlmostEqual(v_off - p_off, 0.5)        # valve closes 0.5 s after pump
        self.assertFalse(ever_on(16) or ever_on(18))
        self.assertEqual(d.actions, [{"zone": 2, "seconds": 15, "source": "auto"}])

    def test_test_mode_never_switches_relays_on(self):
        reset(TEST_MODE=True)
        SERVER["reply"] = reply(zones_water=(1, 2, 3), manual=[{"zone": 1, "seconds": 10}])
        d = main.Device()
        d.cycle()
        NET["connected"] = False
        ADC_VALUES.update({34: 3400, 35: 3400, 32: 3400})
        CLOCK.sleep(10000)
        d.cycle()                                     # offline plan too
        for pin in VALVES + [PUMP]:
            self.assertFalse(ever_on(pin), "TEST_MODE switched pin %d on" % pin)
        self.assertIsNone(d.wdt, "no watchdog in TEST_MODE")

    def test_server_asking_too_long_is_capped_at_20(self):
        reset(MAX_WATER_S=999)
        SERVER["reply"] = reply(zones_water=(1,), seconds=600)
        main.Device().cycle()
        (p_on, p_off), = relay_on_periods(PUMP)
        self.assertAlmostEqual(p_off - p_on, 20)

    def test_one_plant_at_a_time(self):
        reset()
        SERVER["reply"] = reply(zones_water=(1, 2, 3), seconds=10)
        main.Device().cycle()
        state = {16: OFF, 17: OFF, 18: OFF, 19: OFF}
        for _, p, v in EVENTS:
            state[p] = v
            open_valves = sum(1 for x in VALVES if state[x] == ON)
            self.assertLessEqual(open_valves, 1)
            if state[PUMP] == ON:
                self.assertEqual(open_valves, 1, "pump must never run with all valves closed")
        self.assertEqual(len(relay_on_periods(PUMP)), 3)

    def test_cooldown_and_daily_limit(self):
        reset(COOLDOWN_S=600, MAX_WATERINGS_PER_DAY=2)
        SERVER["reply"] = reply(zones_water=(1,), seconds=10)
        d = main.Device()
        d.cycle()
        CLOCK.sleep(60)
        d.cycle()                                    # too soon
        self.assertEqual(len(relay_on_periods(16)), 1)
        CLOCK.sleep(700)
        d.cycle()                                    # allowed again
        CLOCK.sleep(700)
        d.cycle()                                    # daily limit (2) reached
        self.assertEqual(len(relay_on_periods(16)), 2)

    def test_sensor_fault_blocks_automatic_watering(self):
        reset()
        ADC_VALUES[34] = 4095
        SERVER["reply"] = reply(zones_water=(1,), seconds=15)   # even if the server is wrong
        d = main.Device()
        d.cycle()
        self.assertFalse(ever_on(16))
        body = SERVER["posts"][0]["body"]
        self.assertIsNone(body["soil"][0])
        self.assertEqual(body["raw"][0], 4095)
        self.assertEqual(SERVER["posts"][0]["headers"]["x-device-key"], "k123")

    def test_manual_water_now(self):
        reset()
        SERVER["reply"] = reply(manual=[{"zone": 3, "seconds": 50}])
        main.Device().cycle()
        (p_on, p_off), = relay_on_periods(PUMP)
        self.assertAlmostEqual(p_off - p_on, 20)
        self.assertEqual(len(relay_on_periods(18)), 1)

    def test_offline_backup_when_wifi_down(self):
        reset()
        NET["connected"] = False
        ADC_VALUES.update({34: 3300, 35: 2450, 32: 4095})   # plant1 ~10% dry, plant2 50%, plant3 fault
        d = main.Device()
        d.cycle()
        self.assertEqual(len(relay_on_periods(16)), 1)
        self.assertFalse(ever_on(17))
        self.assertFalse(ever_on(18))
        (p_on, p_off), = relay_on_periods(PUMP)
        self.assertAlmostEqual(p_off - p_on, 8)
        self.assertEqual(SERVER["posts"], [])

    def test_offline_backup_when_server_fails_and_retries(self):
        reset()
        ADC_VALUES[34] = 3300
        SERVER["error"] = OSError("timeout")
        d = main.Device()
        d.cycle()
        self.assertEqual(len(relay_on_periods(16)), 1)
        self.assertEqual(len(d.actions), 1, "offline watering is reported next time")
        SERVER["error"] = None
        SERVER["reply"] = reply()
        CLOCK.sleep(60)
        d.cycle()
        self.assertEqual(len(SERVER["posts"]), 2, "keeps retrying the server")
        self.assertEqual(SERVER["posts"][1]["body"]["actions"][0]["source"], "offline")
        self.assertEqual(d.actions, [])

    def test_bad_server_reply_uses_offline_rule(self):
        reset()
        ADC_VALUES[34] = 3300
        SERVER["reply"] = Response(ValueError("not json"))
        main.Device().cycle()
        self.assertEqual(len(relay_on_periods(16)), 1)
        reset()
        SERVER["reply"] = Response({"ok": False}, status=500)
        main.Device().cycle()
        self.assertFalse(ever_on(16))      # 50% soil: offline rule says no

    def test_error_while_watering_turns_everything_off(self):
        reset()
        SERVER["reply"] = reply(zones_water=(1,), seconds=10)
        d = main.Device()
        Pin.explode_on = (PUMP, ON)        # pump relay fails to switch on
        with self.assertRaises(OSError):
            d.cycle()
        Pin.explode_on = None
        # water_zone's own cleanup must have closed the valve (no manual all_off here)
        self.assertEqual(len(relay_on_periods(16)), 1)
        self.assertIsNotNone(relay_on_periods(16)[0][1], "valve must be closed again")
        self.assertFalse(ever_on(PUMP))

    def test_error_in_cycle_is_caught_and_loop_continues(self):
        reset()
        d = main.Device()
        calls = {"n": 0}

        def bad_cycle():
            calls["n"] += 1
            d.relays.set("valve1", True)
            if calls["n"] == 1:
                raise ValueError("boom")
            raise KeyboardInterrupt()
        d.cycle = bad_cycle
        with self.assertRaises(KeyboardInterrupt):
            d.run_forever()
        self.assertEqual(calls["n"], 2, "loop kept going after the first error")
        self.assertEqual([v for _, p, v in EVENTS if p == 16][-1], OFF)

    def test_run_forever_turns_off_on_exit(self):
        reset()
        SERVER["reply"] = reply(zones_water=(1,), seconds=10)
        d = main.Device()

        def stop(*a):
            raise KeyboardInterrupt()
        d.cycle = lambda: (d.relays.set("valve1", True), d.relays.set("pump", True), stop())
        with self.assertRaises(KeyboardInterrupt):
            d.run_forever()
        last = {}
        for _, p, v in EVENTS:
            last[p] = v
        self.assertEqual(last[PUMP], OFF)
        self.assertEqual(last[16], OFF)

    def test_random_server_replies_never_break_safety(self):
        import random
        rnd = random.Random(7)
        reset(COOLDOWN_S=600, MAX_WATERINGS_PER_DAY=6)
        ADC_VALUES[35] = 4095                       # plant 2 sensor is faulty the whole time
        d = main.Device()
        for _ in range(300):
            ADC_VALUES[34] = rnd.choice([3300, 2900, 2450, 1500])
            ADC_VALUES[32] = rnd.choice([3300, 2900, 2450, 1500])
            NET["connected"] = rnd.random() > 0.15
            SERVER["error"] = OSError("down") if rnd.random() < 0.1 else None
            zones = [{"id": i, "water": rnd.random() < 0.6, "seconds": rnd.choice([0, 5, 20, 21, 600, -3, "x"]),
                      "rule": "R5", "reason": "fuzz"} for i in (1, 2, 3)]
            manual = [{"zone": rnd.choice([1, 3, 7]), "seconds": rnd.choice([10, 99])}] if rnd.random() < 0.1 else []
            SERVER["reply"] = Response({"ok": True, "zones": zones, "manual": manual})
            d.cycle()
            CLOCK.sleep(rnd.choice([30, 60, 300, 900]))
        # pump never on more than 20 s, never with all valves closed, max one valve open
        for start, end in relay_on_periods(PUMP):
            self.assertIsNotNone(end)
            self.assertLessEqual(end - start, 20.0001)
        state = {16: OFF, 17: OFF, 18: OFF, 19: OFF}
        for _, p, v in EVENTS:
            state[p] = v
            opened = sum(1 for x in VALVES if state[x] == ON)
            self.assertLessEqual(opened, 1)
            if state[PUMP] == ON:
                self.assertEqual(opened, 1)
        self.assertFalse(ever_on(17), "faulty plant 2 must never be watered automatically")
        # waterings of the same plant are at least 60 s apart (the manual minimum);
        # the 600 s automatic cooldown itself is tested in test_cooldown_and_daily_limit
        for pin in (16, 18):
            starts = [s for s, _ in relay_on_periods(pin)]
            for a, b in zip(starts, starts[1:]):
                self.assertGreaterEqual(b - a, 60)
        self.assertTrue(relay_on_periods(16), "fuzz should have produced some watering")

    def test_dht_failure_still_reports(self):
        reset()
        DHT_VALUES["fail"] = True
        SERVER["reply"] = reply()
        main.Device().cycle()
        body = SERVER["posts"][0]["body"]
        self.assertIsNone(body["temperature"])
        self.assertEqual(len(body["soil"]), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
