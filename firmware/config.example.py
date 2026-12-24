# AquaPulse ESP32 settings (MicroPython).
#
# 1. Copy this file to "config.py" (config.py is git-ignored, so your WiFi
#    password and device key never go to GitHub).
# 2. Fill in WiFi, SERVER_URL and DEVICE_KEY.
# 3. In Thonny: save config.py AND main.py onto the ESP32 ("MicroPython device").

# ---------- Safety switch ----------
# True  = only PRINT what it would do; relays are never switched ON.
# False = really open valves and run the pump. Only after docs/MONDAY.md step 5.
TEST_MODE = True

# ---------- WiFi (use a phone hotspot: college WiFi with a login page won't work) ----------
WIFI_SSID = "your-hotspot-name"
WIFI_PASSWORD = "your-hotspot-password"

# ---------- Server ----------
SERVER_URL = "https://aquapulse-phi.vercel.app/api/reading"
DEVICE_KEY = "same-value-as-DEVICE_KEY-in-Vercel"
HTTP_TIMEOUT_S = 10

# ---------- Pins (match docs/wiring.md) ----------
SOIL_PINS = [34, 35, 32]          # Plant 1, 2, 3 analog outputs (AO)
DHT_PIN = 4
DHT_TYPE = "DHT11"                # "DHT22" in the Wokwi simulator
VALVE_PINS = [16, 17, 18]         # relay IN1, IN2, IN3
PUMP_PIN = 19                     # relay IN4
RELAY_ACTIVE_LOW = True           # most 4-channel boards: LOW = ON. Set False if relays work backwards.

# ---------- Soil calibration (from test_hardware.py) ----------
# Raw reading with the probe in DRY AIR, and in a GLASS OF WATER, per sensor.
# Placeholders until calibrated:
DRY_RAW = [3500, 3500, 3500]
WET_RAW = [1400, 1400, 1400]
FAULT_HIGH = 4090                 # raw >= this = "check sensor" (unplugged / out of soil / 5V)
FAULT_LOW = 20                    # raw <= this = "check sensor" (short circuit)

# ---------- Safety limits (the ESP32 enforces these even if the server is wrong) ----------
MAX_WATER_S = 20                  # never more than this per watering (code also caps at 20)
COOLDOWN_S = 600                  # wait 10 min before watering the same plant again
MANUAL_COOLDOWN_S = 60            # "Water now" from the website: at least 1 min apart
MAX_WATERINGS_PER_DAY = 6         # per plant, rolling 24 hours

# ---------- Offline backup (WiFi or server down) ----------
OFFLINE_DRY_BELOW = 20            # % moisture: water only if drier than this
OFFLINE_WATER_S = 8

# ---------- Timing ----------
CHECK_EVERY_S = 60                # how often to read and report (server can ask for another value)
USE_WATCHDOG = True               # auto-restart if the program freezes (only when TEST_MODE is False)
