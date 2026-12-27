"""Weather from Open-Meteo (https://open-meteo.com): free, no API key needed."""
from urllib.parse import urlencode

from . import net
from .util import round1

HOURS_AHEAD = 6


def get_weather(lat, lon, http=None):
    http = http or net.request
    query = urlencode({
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation",
        "hourly": "precipitation,precipitation_probability",
        "forecast_hours": str(HOURS_AHEAD),
        "wind_speed_unit": "kmh",
        "timezone": "auto",
    })
    r = http("https://api.open-meteo.com/v1/forecast?" + query, timeout=5)
    if not r.ok:
        raise RuntimeError("Open-Meteo returned %s" % r.status)
    data = r.json() or {}
    current = data.get("current") or {}
    hourly = data.get("hourly") or {}
    rain = hourly.get("precipitation") or []
    chance = hourly.get("precipitation_probability") or []
    return {
        "temperatureC": current.get("temperature_2m"),
        "humidity": current.get("relative_humidity_2m"),
        "windKmh": current.get("wind_speed_10m"),
        "rainNowMm": current.get("precipitation") or 0,
        "rainNext6hMm": round1(sum(v or 0 for v in rain)),
        "rainChanceNext6h": max([v or 0 for v in chance]) if chance else 0,
    }
