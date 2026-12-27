"""Fake ESP32: behaves like firmware/main.py so the backend and dashboard can be
tested before the hardware is ready.

    Terminal 1:  python3 tools/local_server.py
    Terminal 2:  python3 tools/simulate_device.py

Options:
    --url https://aquapulse-phi.vercel.app/api/reading   (default: http://localhost:3000/api/reading)
    --ticks 12      number of readings          --delay 1    seconds between readings
    --key ABC       device key (default: DEVICE_KEY from .env)
    --fault 2       make plant 2's sensor read 4095 (unplugged) to test "check sensor"

Soil slowly dries; when the server says water, the fake plant gets wetter.
"""
import argparse
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from backend.envfile import load_env  # noqa: E402

DRY_RAW, WET_RAW = 3500, 1400          # same calibration as the ESP32
WET_PER_SECOND = 1.2                   # % gained per second of watering
MAX_SECONDS = 20                       # the ESP32's own cap


def to_raw(pct):
    return int(DRY_RAW - (pct / 100) * (DRY_RAW - WET_RAW) + 0.5)


def post(url, key, payload):
    headers = {"Content-Type": "application/json"}
    if key:
        headers["x-device-key"] = key
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        try:
            return e.code, json.loads(text)
        except ValueError:
            return e.code, {"ok": False, "error": text[:100]}


def main():
    load_env(os.path.join(ROOT, ".env"))
    ap = argparse.ArgumentParser(description="Fake ESP32 for AquaPulse")
    ap.add_argument("--url", default="http://localhost:3000/api/reading")
    ap.add_argument("--ticks", type=int, default=12)
    ap.add_argument("--delay", type=float, default=1.0)
    ap.add_argument("--key", default=os.environ.get("DEVICE_KEY", ""))
    ap.add_argument("--fault", type=int, default=0)
    a = ap.parse_args()
    if not a.url.rstrip("/").endswith("/api/reading"):
        a.url = a.url.rstrip("/") + "/api/reading"

    soil = [55.0, 34.0, 22.0]              # starting moisture %
    dry_rate = [3, 4, 2.5]                 # % lost per tick
    actions = []
    print("Fake ESP32 -> %s%s\n" % (a.url, "  (plant %d sensor unplugged)" % a.fault if a.fault else ""))

    for t in range(1, a.ticks + 1):
        payload = {
            "soil": [None if a.fault == i + 1 else round(p, 1) for i, p in enumerate(soil)],
            "raw": [4095 if a.fault == i + 1 else to_raw(p) for i, p in enumerate(soil)],
            "temperature": round(27 + random.random() * 6, 1),
            "humidity": round(45 + random.random() * 20, 1),
            "actions": actions, "test_mode": True, "fw": "simulator",
        }
        try:
            code, data = post(a.url, a.key, payload)
            if code != 200 or not data.get("ok"):
                raise RuntimeError(data.get("error") or "HTTP %s" % code)
        except Exception as err:
            print("Tick %d: server problem (%s) - the real ESP32 would use its offline rule here.\n" % (t, err))
            soil = [max(5, s - r) for s, r in zip(soil, dry_rate)]
            time.sleep(a.delay)
            continue

        if t == 1:
            w = data.get("weather")
            print("Weather: %s°C, %s%% humidity, wind %s km/h, rain next 6 h %s mm (%s%% chance)"
                  % (w["temperatureC"], w["humidity"], w["windKmh"], w["rainNext6hMm"], w["rainChanceNext6h"])
                  if w else "Weather unavailable: %s" % data.get("weatherError"))
            print("Storage: %s%s\n" % (data["storage"], " (ERROR: %s)" % data["storageError"] if data.get("storageError") else ""))

        print("Tick %d  temp %s°C  humidity %s%%" % (t, payload["temperature"], payload["humidity"]))
        actions = []
        todo = [{"zone": z["id"], "seconds": z["seconds"], "source": "auto"} for z in data["zones"] if z["water"]]
        todo += [dict(m, source="manual") for m in data.get("manual") or []]
        for z in data["zones"]:
            act = "WATER %ss" % z["seconds"] if z["water"] else "skip"
            soil_text = "--" if z["soil"] is None else z["soil"]
            print("  Plant %d  soil %5s%%  %s -> %-9s %s" % (z["id"], soil_text, z["rule"], act, z["reason"]))
        for m in data.get("manual") or []:
            print('  Manual "Water now": plant %d for %ds' % (m["zone"], m["seconds"]))
        for job in todo:                   # one plant at a time, capped like the real device
            secs = min(job["seconds"], MAX_SECONDS)
            if a.fault != job["zone"]:
                soil[job["zone"] - 1] = min(80, soil[job["zone"] - 1] + secs * WET_PER_SECOND)
            actions.append({"zone": job["zone"], "seconds": secs, "source": job["source"]})
        soil = [max(5, s - r) for s, r in zip(soil, dry_rate)]
        print("")
        time.sleep(a.delay)


if __name__ == "__main__":
    main()
