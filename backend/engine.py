"""One place that turns readings into decisions. Used by the ESP32 endpoint,
the dashboard's demo mode, and the plant chat's "what if" simulations,
so all three always agree."""
import os
import threading
import time

from . import config
from .decide import decide_zone
from .predict import create_model, parse_records
from .sensors import check_air, check_soil
from .weather import get_weather

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATASET = os.path.join(ROOT, "irrigation_dataset.csv")

_model = None
_model_lock = threading.Lock()


def get_model():
    """Loads the dataset once per server start (about half a second)."""
    global _model
    if _model is None:
        with _model_lock:
            if _model is None:
                with open(DATASET, encoding="utf-8") as f:
                    _model = create_model(parse_records(f.read()))
    return _model


# Weather is cached for 10 minutes so the free API isn't called on every request.
# A slow or broken internet connection never holds up a reading for long:
# after WEATHER_DEADLINE seconds the decision is made without weather.
WEATHER_DEADLINE = 6
_weather = {"at": 0.0, "value": None, "error": None}
_weather_lock = threading.Lock()


def get_cached_weather(fetch=None):
    global _weather
    if time.time() - _weather["at"] < 600 and (_weather["value"] or _weather["error"]):
        return dict(_weather)
    if not _weather_lock.acquire(timeout=WEATHER_DEADLINE):
        return dict(_weather, error=_weather["error"] or "Weather lookup still running")
    try:
        if time.time() - _weather["at"] < 600 and (_weather["value"] or _weather["error"]):
            return dict(_weather)          # another request fetched it while we waited
        box = {}

        def work():
            try:
                box["value"] = (fetch or get_weather)(config.LOCATION["lat"], config.LOCATION["lon"])
            except Exception as err:      # no internet, API down...
                box["error"] = str(err)

        t = threading.Thread(target=work, daemon=True)
        t.start()
        t.join(WEATHER_DEADLINE)
        if "value" in box:
            _weather = {"at": time.time(), "value": box["value"], "error": None}
        else:
            error = box.get("error") or "Weather service too slow (over %d s)" % WEATHER_DEADLINE
            _weather = {"at": time.time() - 480, "value": None, "error": error}  # retry in ~2 min
        return dict(_weather)
    finally:
        _weather_lock.release()


def reset_weather_cache_for_tests():
    global _weather
    _weather = {"at": 0.0, "value": None, "error": None}


def prime_weather_for_tests(value, error=None):
    global _weather
    _weather = {"at": time.time(), "value": value, "error": error}


def evaluate(reading, weather=None, last_water_times=None, now=None, zones=None):
    """reading: {soil:[%,%,%], raw:[r,r,r], temperature, humidity}"""
    model = get_model()
    zones = zones or config.ZONES
    last_water_times = last_water_times or {}
    air = check_air(reading.get("temperature"), reading.get("humidity"), weather)
    wind = (weather or {}).get("windKmh")
    wind = 5 if wind is None else wind
    # Seasonal value, NOT the 6-hour forecast (see docs/DECISIONS.md).
    rainfall = config.SEASONAL_RAINFALL_MM if config.SEASONAL_RAINFALL_MM is not None else model.median_rainfall
    soil_list = reading.get("soil") if isinstance(reading.get("soil"), list) else []
    raw_list = reading.get("raw") if isinstance(reading.get("raw"), list) else []
    pick = lambda arr, i: arr[i] if i < len(arr) else None

    results = []
    for i, zone in enumerate(zones):
        soil = check_soil(pick(raw_list, i), pick(soil_list, i))
        prediction = None
        if soil["ok"] and air["temperature"] is not None and air["humidity"] is not None:
            prediction = model.predict({
                "Soil_Moisture": soil["percent"], "Crop_Growth_Stage": zone["stage"],
                "Mulching_Used": zone["mulching"], "Wind_Speed_kmh": wind,
                "Temperature_C": air["temperature"], "Rainfall_mm": rainfall,
                "Humidity": air["humidity"], "Crop_Type": zone["crop"],
            })
        d = decide_zone(zone, soil, prediction, weather, last_water_times.get(zone["id"]), now)
        d["outOfRange"] = prediction["outOfRange"] if prediction else []
        results.append(d)

    return {
        "used": {"temperature": air["temperature"], "humidity": air["humidity"],
                 "tempSource": air["tempSource"], "humiditySource": air["humiditySource"],
                 "windKmh": wind, "seasonalRainfallMm": int(rainfall + 0.5)},
        "airNotes": air["notes"],
        "zones": results,
    }
