"""All AquaPulse settings in one place. Secrets come from environment
variables (.env on the laptop, Vercel settings online), never from code."""
import math
import os


def num_env(name, fallback):
    value = os.environ.get(name, "")
    if value == "":
        return fallback
    try:
        n = float(value)
    except ValueError:
        return fallback
    return n if math.isfinite(n) else fallback


# ---- The 3 plants. Change names/crops here (crop must be one the dataset knows:
# Wheat, Maize, Rice, Cotton, Potato, Sugarcane). ----
ZONES = [
    {"id": 1, "name": "Plant 1", "crop": "Wheat", "stage": "Vegetative", "mulching": "No", "dryBelow": 30},
    {"id": 2, "name": "Plant 2", "crop": "Maize", "stage": "Vegetative", "mulching": "No", "dryBelow": 30},
    {"id": 3, "name": "Plant 3", "crop": "Rice", "stage": "Vegetative", "mulching": "No", "dryBelow": 30},
]

RULES = {
    "criticalBelow": 15,        # % soil: water even if rain is coming (only with a healthy sensor)
    "rainSkipChance": 60,       # % chance of rain in the next 6 h that counts as "rain coming"
    "rainSkipMm": 2,            # ...and at least this many mm expected
    "seconds": {"High": 20, "Medium": 15, "Low": 10},
    "maxSeconds": 20,           # hard cap for one watering (the ESP32 has its own cap too)
    "cooldownMinutes": 10,      # wait before watering the same plant again
    "nextCheckSeconds": 60,     # how often the ESP32 should send readings
    "offlineAfterSeconds": 180, # dashboard shows "ESP32 offline" after this long
}

# Raw ADC values (0-4095) at the very ends usually mean a wiring problem,
# not real moisture: 4095 = sensor not connected / out of soil / over 3.3V,
# near 0 = short circuit.
SENSOR = {
    "rawFaultHigh": 4090,
    "rawFaultLow": 20,
    "humidityMin": 20, "humidityMax": 90,   # DHT11 reliable range
    "tempMin": 0, "tempMax": 50,            # DHT11 range
}

LOCATION = {
    "lat": num_env("FARM_LAT", 20.59),      # fallback: centre of India
    "lon": num_env("FARM_LON", 78.96),
}

# See docs/DECISIONS.md: the dataset's Rainfall_mm is seasonal-scale (0-1999 mm),
# so the model gets a fixed seasonal value, never the 6-hour forecast.
SEASONAL_RAINFALL_MM = num_env("SEASONAL_RAINFALL_MM", None)

MANUAL = {
    "maxSeconds": 20,
    "defaultSeconds": 10,
    "pinMaxFails": 5,           # wrong PINs allowed...
    "pinWindowMinutes": 15,     # ...per this many minutes, per visitor
    "commandExpiryMinutes": 10,
    "maxPerHour": 10,           # successful "Water now" requests per visitor per hour
}

CHAT = {
    "maxMessageChars": 300,
    "perMinute": 6,             # messages per visitor per minute
    "perDay": 60,
    "model": os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite",
    "timeoutSeconds": 12,
}
