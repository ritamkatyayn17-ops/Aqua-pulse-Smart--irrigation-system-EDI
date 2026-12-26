# Try the ESP32 code in Wokwi (free, in the browser)

Status: these files were written but **not yet run in Wokwi** (it can't be run
from this laptop's tools). Expect to fix small things the first time.

The simulator has 3 knobs standing in for the soil sensors (GPIO 34/35/32), a
DHT22 standing in for the DHT11 (GPIO 4), and 4 LEDs for valves 1-3 and the pump (GPIO 16-19).

## Steps

1. Go to https://wokwi.com and start a new **MicroPython on ESP32** project.
2. Open the `diagram.json` tab and replace everything with `firmware/wokwi/diagram.json`.
3. Replace `main.py` with `firmware/main.py`.
4. Add a new file `config.py` with the contents of `firmware/config.example.py`, then change:
   ```python
   TEST_MODE = False            # LEDs are safe to switch
   WIFI_SSID = "Wokwi-GUEST"
   WIFI_PASSWORD = ""
   DHT_TYPE = "DHT22"           # Wokwi has no DHT11
   RELAY_ACTIVE_LOW = False     # LEDs light on HIGH
   DRY_RAW = [4000, 4000, 4000] # knob fully one way = dry
   WET_RAW = [500, 500, 500]
   COOLDOWN_S = 60              # faster demo
   ```
   For `SERVER_URL` use your deployed site (`https://aquapulse-phi.vercel.app/api/reading`)
   and the real `DEVICE_KEY`. Wokwi can reach the internet but **not** your laptop's localhost,
   so this needs the Vercel deploy (docs/MY_TASKS.md).
5. Press the green Play button.

## What to try

- Turn a knob to "dry" (not all the way: the very end reads 4095, which counts as
  **check sensor**). The valve LED lights, then the pump LED, then both go out.
- Turn a knob all the way: the log says `CHECK SENSOR` and that plant is not watered.
- Set a wrong `SERVER_URL`: the log says `OFFLINE backup plan` and only very dry plants get water.
