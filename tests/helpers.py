"""Shared test setup: project path, clean settings, fake requests and weather."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# Tests never use real keys or accounts.
for _k in ("DEVICE_KEY", "WATER_PIN", "GEMINI_API_KEY", "SUPABASE_URL", "SUPABASE_SECRET_KEY", "VERCEL",
           "SEASONAL_RAINFALL_MM"):
    os.environ.pop(_k, None)

from backend.web import Request  # noqa: E402

WEATHER_DRY = {"temperatureC": 30, "humidity": 55, "windKmh": 6, "rainNowMm": 0, "rainNext6hMm": 0, "rainChanceNext6h": 5}
WEATHER_RAIN = {"temperatureC": 26, "humidity": 80, "windKmh": 9, "rainNowMm": 0.4, "rainNext6hMm": 12, "rainChanceNext6h": 90}


def req(method="POST", body=None, headers=None, ip="1.2.3.4", query=None):
    h = {"x-forwarded-for": ip}
    h.update(headers or {})
    return Request(method, "/api/x", h, b"" if body is None else body, ip, query or {})


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def exists(name):
    return os.path.exists(os.path.join(ROOT, name))
