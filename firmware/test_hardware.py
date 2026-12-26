# AquaPulse hardware test (MicroPython). Open in Thonny and press Run (F5).
# It does NOT need WiFi or the server. Uses pins and relay settings from config.py.
#
#   1 = Sensors: prints raw soil values + DHT11 every second (for calibration)
#   2 = Relays:  clicks each relay one by one (asks before anything switches)
#   3 = Both
#
# Calibration: watch the raw numbers with each probe in DRY AIR, then in a GLASS
# OF WATER. Write both numbers into DRY_RAW / WET_RAW in config.py.

import time
import machine
import config

ACTIVE_LOW = getattr(config, "RELAY_ACTIVE_LOW", True)
ON, OFF = (0, 1) if ACTIVE_LOW else (1, 0)
NAMES = ["Valve 1 (Plant 1)", "Valve 2 (Plant 2)", "Valve 3 (Plant 3)", "Pump"]
PINS = list(config.VALVE_PINS) + [config.PUMP_PIN]

# Relays OFF first, before anything else.
relays = [machine.Pin(p, machine.Pin.OUT, value=OFF) for p in PINS]


def all_off():
    for r in relays:
        r.value(OFF)


def test_sensors(seconds=60):
    import dht
    adcs = []
    for p in config.SOIL_PINS:
        a = machine.ADC(machine.Pin(p))
        a.atten(machine.ADC.ATTN_11DB)
        adcs.append(a)
    d = dht.DHT22(machine.Pin(config.DHT_PIN)) if getattr(config, "DHT_TYPE", "DHT11") == "DHT22" \
        else dht.DHT11(machine.Pin(config.DHT_PIN))
    print("\nSENSOR TEST for", seconds, "s. Move each probe: dry air -> glass of water.")
    print("Raw: about 3000-4095 = dry, about 1000-2000 = wet. 4095 that never changes = wiring problem.\n")
    lows = [4095] * len(adcs)
    highs = [0] * len(adcs)
    for _ in range(seconds):
        raws = []
        for i, a in enumerate(adcs):
            vals = sorted(a.read() for _ in range(9))
            r = vals[4]
            raws.append(r)
            lows[i] = min(lows[i], r)
            highs[i] = max(highs[i], r)
        try:
            d.measure()
            air = "temp %s C  humidity %s %%" % (d.temperature(), d.humidity())
        except Exception as e:
            air = "DHT11 error: %s" % e
        print("Soil raw  P1 %4d  P2 %4d  P3 %4d   |  %s" % (raws[0], raws[1], raws[2], air))
        time.sleep(1)
    print("\nRESULT per sensor (lowest = wettest, highest = driest seen):")
    for i in range(len(adcs)):
        changed = highs[i] - lows[i]
        verdict = "OK, it responds" if changed > 300 else "DID NOT CHANGE - check wiring / 3V3 / dip it in water"
        print("  Plant %d: highest %4d  lowest %4d  -> %s" % (i + 1, highs[i], lows[i], verdict))
    print("Put the dry-air numbers in DRY_RAW and the in-water numbers in WET_RAW in config.py.")


def test_relays():
    print("\nRELAY TEST. First time: do it with the 12V adapter UNPLUGGED (you only hear clicks).")
    if input("Type yes to start: ").strip().lower() != "yes":
        print("Skipped.")
        return
    try:
        for i in range(3):
            print(NAMES[i], "ON for 1 s")
            relays[i].value(ON)
            time.sleep(1)
            relays[i].value(OFF)
            time.sleep(0.5)
        # The pump only ever runs with a valve open.
        print("Pump test: Valve 1 opens, then pump ON for 2 s")
        relays[0].value(ON)
        time.sleep(0.5)
        relays[3].value(ON)
        time.sleep(2)
        relays[3].value(OFF)
        time.sleep(0.5)
        relays[0].value(OFF)
        print("Done. Did all 4 click? If they clicked at the WRONG times (on when they should be off),")
        print("set RELAY_ACTIVE_LOW = False in config.py.")
    finally:
        all_off()


try:
    choice = input("1 = sensors, 2 = relays, 3 = both: ").strip()
    if choice in ("1", "3"):
        test_sensors()
    if choice in ("2", "3"):
        test_relays()
finally:
    all_off()
    print("All relays OFF.")
