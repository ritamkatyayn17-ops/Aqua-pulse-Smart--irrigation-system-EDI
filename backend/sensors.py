"""Checks every sensor value before anything is decided.
A bad soil sensor marks ONLY that plant as "check sensor"; the others carry on."""
from .config import SENSOR
from .util import to_num, round1, clean_num


def check_soil(raw_in, percent_in):
    """One soil sensor. raw = ADC value 0-4095 (preferred), percent = 0-100."""
    raw = to_num(raw_in)
    percent = to_num(percent_in)
    if raw is not None:
        if raw >= SENSOR["rawFaultHigh"]:
            return {"ok": False, "raw": raw, "percent": None,
                    "problem": "Raw reading stuck at maximum (4095): sensor unplugged, out of soil, or getting more than 3.3V"}
        if raw <= SENSOR["rawFaultLow"]:
            return {"ok": False, "raw": raw, "percent": None,
                    "problem": "Raw reading near 0: possible short circuit in the sensor wiring"}
    if percent is None or percent < 0 or percent > 100:
        return {"ok": False, "raw": raw, "percent": None, "problem": "Moisture value missing or invalid"}
    return {"ok": True, "raw": raw, "percent": round1(percent), "problem": None}


def check_air(temp_in, humidity_in, weather):
    """DHT11 values; falls back to the weather forecast when the sensor looks wrong."""
    t, h = to_num(temp_in), to_num(humidity_in)
    weather = weather or {}
    notes = []
    temperature, humidity = t, h
    temp_source = humidity_source = "sensor"

    if t is None or t < SENSOR["tempMin"] or t > SENSOR["tempMax"]:
        notes.append("DHT11 temperature %s°C is outside 0-50°C" % clean_num(t) if t is not None
                     else "DHT11 temperature missing")
        temperature, temp_source = to_num(weather.get("temperatureC")), "weather"
    if h is None or h < SENSOR["humidityMin"] or h > SENSOR["humidityMax"]:
        notes.append("DHT11 humidity %s%% is outside its reliable 20-90%% range" % clean_num(h) if h is not None
                     else "DHT11 humidity missing")
        humidity, humidity_source = to_num(weather.get("humidity")), "weather"
    if temperature is None:
        temp_source = "none"
    if humidity is None:
        humidity_source = "none"
    return {"temperature": temperature, "humidity": humidity, "tempSource": temp_source,
            "humiditySource": humidity_source, "notes": notes, "sensorTemp": t, "sensorHumidity": h}
