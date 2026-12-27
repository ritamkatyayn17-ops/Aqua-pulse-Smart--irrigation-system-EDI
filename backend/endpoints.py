"""The four AquaPulse endpoints. Each takes a Request and returns a Response.

  POST /api/reading   ESP32 sends readings, gets watering decisions back
  GET  /api/status    dashboard data (live), or ?demo=1 for demo mode
  POST /api/water     "Water now" button (PIN checked here, on the server)
  POST /api/chat      "Talk to your plant" (can never water or change settings)
"""
import math
import os

from . import storage
from .config import CHAT, MANUAL, RULES, ZONES
from .decide import RULE_NAMES
from .engine import evaluate, get_cached_weather
from .plantchat import (EXTRACT_SCHEMA, EXTRACT_SYSTEM, LANGS, GeminiUnavailable, answer_system_prompt,
                        ask_gemini, build_answer_input, fallback_reply, looks_like_what_if, proof_card,
                        regex_extract, simulate, validate_what_if)
from .sensors import check_air
from .util import iso, iso_ago, iso_in, now_utc, parse_iso, round1, to_num
from .web import method_not_allowed, reply, safe_equal, visitor_key


def _zone_id(v):
    n = to_num(v)
    return int(n) if n is not None and n in (1, 2, 3) else None


def _arr3(a):
    return [to_num(a[i]) if i < len(a) else None for i in range(3)] if isinstance(a, list) else [None, None, None]


# =================== POST /api/reading (ESP32, every minute) ===================
# Request JSON, header "x-device-key: <DEVICE_KEY>":
#   {"soil": [42.5, null, 55.1], "raw": [2100, 4095, 1800], "temperature": 29.0, "humidity": 61,
#    "actions": [{"zone": 1, "seconds": 15, "source": "auto"}], "test_mode": true}
# The ESP32 waters zones ONE AT A TIME and still applies its own safety limits.
def reading(req):
    if req.method != "POST":
        return method_not_allowed("POST")
    device_key = os.environ.get("DEVICE_KEY")
    if not device_key and os.environ.get("VERCEL"):
        return reply(503, {"ok": False, "error": "DEVICE_KEY is not set on the server (see docs/MY_TASKS.md)"})
    if device_key and not safe_equal(req.headers.get("x-device-key"), device_key):
        return reply(401, {"ok": False, "error": "Wrong or missing device key"})

    body = req.json_object()
    if not body or (not isinstance(body.get("soil"), list) and not isinstance(body.get("raw"), list)):
        return reply(400, {"ok": False, "error": 'Body must include "soil" and/or "raw" arrays for the 3 plants'})
    test_mode = bool(body.get("test_mode"))
    data = {"soil": _arr3(body.get("soil")), "raw": _arr3(body.get("raw")),
            "temperature": to_num(body.get("temperature")), "humidity": to_num(body.get("humidity")),
            "test_mode": test_mode, "fw": str(body.get("fw") or "")[:20]}
    actions = []
    for a in (body.get("actions") if isinstance(body.get("actions"), list) else [])[:10]:
        zone = _zone_id(a.get("zone")) if isinstance(a, dict) else None
        if zone:
            actions.append({"zone": zone, "seconds": min(to_num(a.get("seconds")) or 0, 60),
                            "source": a.get("source"), "test_mode": test_mode})

    store = storage.get_store()
    w = get_cached_weather()
    weather, weather_error = w["value"], w["error"]

    last_water_times, storage_error = {}, None
    try:
        last_water_times = store.get_last_water_times()
    except Exception as err:
        storage_error = str(err)
    now_iso = iso()
    for a in actions:                       # what the ESP32 just did also counts for the cooldown
        if a["seconds"] > 0:
            last_water_times[a["zone"]] = now_iso

    try:
        result = evaluate(data, weather=weather, last_water_times=last_water_times)
    except Exception as err:
        return reply(500, {"ok": False, "error": "Could not run the model: %s" % err})

    manual = []
    try:
        store.save_reading(data, weather, result["zones"], actions)
        manual = [{"zone": c["zone"], "seconds": min(c["seconds"], MANUAL["maxSeconds"])} for c in store.take_commands()]
    except Exception as err:
        storage_error = str(err)

    return reply(200, {
        "ok": True, "time": now_iso, "nextCheckSeconds": RULES["nextCheckSeconds"],
        "used": result["used"], "airNotes": result["airNotes"],
        "weather": weather, "weatherError": weather_error,
        "storage": store.kind, "storageError": storage_error,
        "zones": [{k: z[k] for k in ("id", "water", "seconds", "status", "rule", "need", "soil", "reason")}
                  for z in result["zones"]],
        "manual": manual,
    })


# =================== GET /api/status ===================
def _air_view(air):
    return {k: air[k] for k in ("temperature", "humidity", "tempSource", "humiditySource",
                                "sensorTemp", "sensorHumidity", "notes")}


def live_status(weather):
    store = storage.get_store()
    latest, storage_error = None, None
    try:
        latest = store.get_latest()
    except Exception as err:
        storage_error = str(err)
    r = (latest or {}).get("reading") or {}
    last_seen = r.get("created_at")
    age = round((now_utc() - parse_iso(last_seen)).total_seconds()) if last_seen else None
    p = r.get("payload") or {}
    air = check_air(p.get("temperature"), p.get("humidity"), weather) if latest else None
    zones = []
    for z in ZONES:
        d = next((x for x in (latest or {}).get("decisions") or [] if int(x["zone"]) == z["id"]), None)
        item = {"id": z["id"], "name": z["name"], "crop": z["crop"], "stage": z["stage"]}
        if not d:
            item["noData"] = True
        else:
            item.update(soil=d["soil"], raw=d["raw"], status=d["status"], rule=d["rule"],
                        ruleName=RULE_NAMES.get(d["rule"], d["rule"]), water=d["water"], seconds=d["seconds"],
                        need=d["need"], reason=d["reason"], decidedAt=d.get("created_at"))
        zones.append(item)
    return {
        "mode": "live", "demo": False, "time": iso(), "storage": store.kind, "storageError": storage_error,
        "device": {"lastSeen": last_seen, "ageSeconds": age,
                   "online": age is not None and age <= RULES["offlineAfterSeconds"],
                   "testMode": bool(r.get("test_mode")), "fw": p.get("fw")},
        "air": _air_view(air) if air else None,
        "zones": zones,
    }


def demo_reading(now_ms=None):
    """Simulated but realistic: values drift slowly with the clock, and plant 3
    "loses" its sensor 3 minutes in every 10 so the warning can be shown."""
    t = (now_ms if now_ms is not None else now_utc().timestamp() * 1000) / 60000   # minutes
    wave = lambda period, phase, lo, hi: lo + (hi - lo) * (0.5 + 0.5 * math.sin(2 * math.pi * t / period + phase))
    soil = [round1(v) for v in (wave(30, 0, 12, 55), wave(45, 2, 25, 65), wave(25, 4, 20, 60))]
    raw = [int(3500 - p * 21 + 0.5) for p in soil]
    if math.floor(t) % 10 >= 7:
        raw[2], soil[2] = 4095, None
    return {"soil": soil, "raw": raw, "temperature": round1(wave(60, 1, 26, 33)),
            "humidity": int(wave(80, 3, 40, 70) + 0.5)}


def demo_status(weather):
    data = demo_reading()
    result = evaluate(data, weather=weather)
    air = check_air(data["temperature"], data["humidity"], weather)
    stages = {z["id"]: z["stage"] for z in ZONES}
    now = iso()
    return {
        "mode": "demo", "demo": True, "time": now, "storage": "none (demo)",
        "device": {"lastSeen": now, "ageSeconds": 0, "online": True, "testMode": True, "fw": "demo"},
        "air": _air_view(air),
        "zones": [dict(z, stage=stages.get(z["id"]), decidedAt=now) for z in result["zones"]],
    }


def status(req):
    if req.method not in ("GET", "HEAD"):
        return method_not_allowed("GET")
    demo = str(req.query.get("demo", "")) in ("1", "true")
    w = get_cached_weather()
    try:
        body = demo_status(w["value"]) if demo else live_status(w["value"])
    except Exception as err:
        return reply(500, {"ok": False, "error": str(err)})
    out = {"ok": True}
    out.update(body)
    out.update(weather=w["value"], weatherError=w["error"],
               manualEnabled=not demo and bool(os.environ.get("WATER_PIN")),
               chatEnabled=bool(os.environ.get("GEMINI_API_KEY")),
               zonesConfig=[{k: z[k] for k in ("id", "name", "crop", "stage")} for z in ZONES])
    return reply(200, out)


# =================== POST /api/water ("Water now") ===================
# A correct request only queues a command; the ESP32 picks it up at its next
# check and still applies its own limits (20 s cap, 60 s apart, daily max).
def water(req):
    if req.method != "POST":
        return method_not_allowed("POST")
    pin_setting = os.environ.get("WATER_PIN")
    if not pin_setting:
        return reply(503, {"ok": False, "error": '"Water now" is not set up (WATER_PIN missing on the server)'})

    body = req.json_object() or {}
    zone = _zone_id(body.get("zone"))
    seconds = MANUAL["defaultSeconds"] if body.get("seconds") is None else to_num(body.get("seconds"))
    if not zone:
        return reply(400, {"ok": False, "error": "zone must be 1, 2 or 3"})
    if seconds is None or not 1 <= round(seconds) <= MANUAL["maxSeconds"]:
        return reply(400, {"ok": False, "error": "seconds must be 1-%d" % MANUAL["maxSeconds"]})
    seconds = int(seconds + 0.5)

    store = storage.get_store()
    key = visitor_key(req)
    try:
        fails = store.count_attempts("pin", key, iso_ago(MANUAL["pinWindowMinutes"] * 60), False)
        if fails >= MANUAL["pinMaxFails"]:
            return reply(429, {"ok": False, "error": "Too many wrong PINs. Try again in %d minutes." % MANUAL["pinWindowMinutes"]})
        if not safe_equal(str(body.get("pin") if body.get("pin") is not None else ""), pin_setting):
            store.add_attempt("pin", key, False)
            left = MANUAL["pinMaxFails"] - fails - 1
            return reply(401, {"ok": False, "error": "Wrong PIN (%d %s left)" % (left, "try" if left == 1 else "tries")})
        if store.count_attempts("pin", key, iso_ago(3600), True) >= MANUAL["maxPerHour"]:
            return reply(429, {"ok": False, "error": 'Too many "Water now" requests this hour'})
        store.add_attempt("pin", key, True)
        store.add_command(zone, seconds, iso_in(MANUAL["commandExpiryMinutes"] * 60))
        return reply(200, {"ok": True, "message": "Queued: plant %d for %d s. The ESP32 waters it at its next check "
                                                  "(about 1 minute), if its own safety limits allow." % (zone, seconds)})
    except Exception as err:
        return reply(500, {"ok": False, "error": "Storage problem: %s" % err})


# =================== POST /api/chat ("Talk to your plant") ===================
# {"zone": 1, "message": "How are you?", "lang": "en"|"hi"|"mr", "demo": false}
def chat(req, ask=None):
    if req.method != "POST":
        return method_not_allowed("POST")
    ask = ask or ask_gemini
    body = req.json_object() or {}
    zone_id = _zone_id(body.get("zone"))
    zone_cfg = next((z for z in ZONES if z["id"] == zone_id), None)
    lang = body.get("lang") if body.get("lang") in LANGS else "en"
    message = body.get("message").strip() if isinstance(body.get("message"), str) else ""
    if not zone_cfg:
        return reply(400, {"ok": False, "error": "zone must be 1, 2 or 3"})
    if not message:
        return reply(400, {"ok": False, "error": "Message is empty"})
    if len(message) > CHAT["maxMessageChars"]:
        return reply(400, {"ok": False, "error": "Message too long (max %d characters)" % CHAT["maxMessageChars"]})

    store = storage.get_store()
    key = visitor_key(req)
    try:
        minute = store.count_attempts("chat", key, iso_ago(60))
        day = store.count_attempts("chat", key, iso_ago(86400))
        if minute >= CHAT["perMinute"] or day >= CHAT["perDay"]:
            return reply(429, {"ok": False, "error": "Too many messages. Please wait a minute."})
        store.add_attempt("chat", key, True)
    except Exception:
        pass   # if storage is down, still answer

    # Facts come from our own code.
    weather = get_cached_weather()["value"]
    demo = bool(body.get("demo"))
    st = demo_status(weather) if demo else live_status(weather)
    zone = next((z for z in st["zones"] if z["id"] == zone_cfg["id"]), None)
    kind = "demo" if demo else ("no_data" if (zone or {}).get("noData") else "live")
    air = st.get("air") or {}
    current = {"soil": (zone or {}).get("soil"), "temperature": air.get("temperature"), "humidity": air.get("humidity")}

    # "What if": extract -> validate -> simulate.
    what = {"isWhatIf": False, "values": {}, "rejected": []}
    extracted_by = None
    if looks_like_what_if(message):
        try:
            what = validate_what_if(ask(system=EXTRACT_SYSTEM, input=message, schema=EXTRACT_SCHEMA, max_tokens=120))
            extracted_by = "gemini"
        except Exception:
            what = validate_what_if(regex_extract(message))
            extracted_by = "regex"

    sim = simulate(zone_cfg, current, weather, what["values"]) if what["isWhatIf"] and what["values"] else None
    shown = sim["zone"] if sim else zone
    w = weather or {}
    proof = proof_card(
        "simulation" if sim else kind, shown,
        sim["input"]["temperature"] if sim else (air.get("temperature") if air.get("temperature") is not None else w.get("temperatureC")),
        sim["weather"]["rainChanceNext6h"] if sim else w.get("rainChanceNext6h"),
        iso() if sim else ((zone or {}).get("decidedAt") or st["device"].get("lastSeen")),
    )

    shown = shown or {}
    facts = {
        "kind": proof["kind"],
        "plant": {"name": zone_cfg["name"], "crop": zone_cfg["crop"], "growthStage": zone_cfg["stage"]},
        "soilMoisturePercent": proof["soil"],
        "airTemperatureC": proof["temperature"],
        "rainChanceNext6hPercent": proof["rainChance"],
        "decision": proof["decision"],
        "ruleUsed": proof["rule"],
        "reason": proof["reason"],
        "aiNeed": shown.get("need"),
        "sensorStatus": "faulty - needs checking" if shown.get("status") == "check_sensor"
                        else ("no reading yet" if shown.get("noData") or not shown else "ok"),
        "deviceOnline": True if demo else bool(st["device"].get("online")),
    }
    if sim:
        facts["simulatedValues"] = what["values"]
    if what["rejected"]:
        facts["ignoredImpossibleValues"] = what["rejected"]

    source, note = "gemini", None
    try:
        text = str(ask(system=answer_system_prompt(lang, zone_cfg), input=build_answer_input(facts, message),
                       max_tokens=300))[:1200]
    except Exception as err:
        source = "fallback"
        note = str(err) if isinstance(err, GeminiUnavailable) else "AI error"
        text = fallback_reply(lang, zone_cfg, shown, bool(sim), what["rejected"], message)

    return reply(200, {"ok": True, "reply": text, "source": source, "note": note, "lang": lang,
                       "simulation": bool(sim), "extractedBy": extracted_by,
                       "simulatedValues": what["values"] if sim else None, "rejected": what["rejected"],
                       "proof": proof, "demo": demo})


ENDPOINTS = {"reading": reading, "status": status, "water": water, "chat": chat}
