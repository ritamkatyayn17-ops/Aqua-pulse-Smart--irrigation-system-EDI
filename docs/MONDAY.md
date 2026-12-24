# Monday 28 Dec: progress check plan

**Goal:** real sensor readings on the live website, with a watering decision for each plant.

Do steps 1-5 with the **12V adapter unplugged**. Only step 6 uses 12V.
**Emergency stop at any time: unplug the 12V adapter.**

---

## Before you leave home

- [ ] `docs/MY_TASKS.md` steps 1-5 done (site deployed, Supabase + keys set, simulator test OK, test data deleted)
- [ ] `firmware/config.py` filled in (hotspot, SERVER_URL, DEVICE_KEY), `TEST_MODE = True`
- [ ] Thonny installed on the laptop
- [ ] Phone hotspot set up (simple name, simple password, **2.4 GHz** if your phone has the option)
- [ ] The app installed on your phone, DEMO MODE working (backup if anything fails)

## Bring

ESP32 + wiring, 12V adapter, **USB data cable**, a cup of water, a dry cloth, the 3 plants,
a water tank with water, a tray or bucket for the first wet test, a multimeter, the laptop.

---

## Step 1: Safety check (5 min)

- 12V adapter **unplugged**
- Buck converter output measured at **5.0V**
- ESP32 on **USB only** (buck's 5V disconnected from VIN)
- Soil sensors' VCC on **3V3** (not 5V)

## Step 2: Copy the files onto the ESP32 (5 min)

In Thonny: **Tools → Options → Interpreter → MicroPython (ESP32)**, pick the USB port.

For each file: open it from the `firmware/` folder → **File → Save as… → MicroPython device** →
same name. Copy these 3:

1. `config.py`
2. `test_hardware.py`
3. `main.py` (do this LAST. Once `main.py` is on the board, it starts by itself at
   every power-on. Press **Stop** in Thonny to stop it.)

## Step 3: Sensor test and calibration (10 min)

Open `test_hardware.py` **from the device** → **Run** → type `1`.

For each soil probe:
1. Hold it in **dry air** for a few seconds → note the raw number (e.g. 3500).
2. Put the fork in **the cup of water** → note the number (e.g. 1500). **It must drop clearly.**
3. At the end it prints "OK, it responds" or "DID NOT CHANGE". If it didn't change:
   check AO wire, GND, and VCC on 3V3.

Edit `config.py` on the device:
```python
DRY_RAW = [3500, 3480, 3520]   # your dry-air numbers, plant 1, 2, 3
WET_RAW = [1500, 1450, 1600]   # your in-water numbers
```
Save. Also check the DHT11 line shows a temperature. Humidity below 20% means it's out of
range; the website will use the weather humidity instead.

## Step 4: Relay click test, still no 12V (5 min)

Run `test_hardware.py` again → type `2` → type `yes`.
You should hear: relay 1, relay 2, relay 3 click once each, then relay 1 + relay 4 (pump) together.

- No clicks: relay VCC/GND, or the board needs 5V on VCC.
- Clicks at the wrong times (ON at start, OFF when it should be ON): set
  `RELAY_ACTIVE_LOW = False` in `config.py`.

## Step 5: Live website with TEST_MODE (10 min). This is Monday's goal.

1. Phone hotspot ON. `TEST_MODE = True` in `config.py`.
2. In Thonny open `main.py` from the device → **Run**.
3. Watch the Thonny log: `WiFi: connected` → `soil %: [...]` → `server plant 1 R… - …`.
4. Open **aquapulse-phi.vercel.app** (LIVE mode, not DEMO). Within about 1 minute:
   - the "ESP32 in TEST_MODE" banner appears
   - 3 plant cards show **real** moisture, the rule and the reason
5. Push one probe into **dry soil** and one into **wet soil**: the numbers and decisions change
   at the next reading (every 60 s).
6. Pull one probe out of the soil: that plant should show **Check sensor** (if it reads 4095).
7. The Thonny log shows `TEST_MODE: would switch ON valve1…` and nothing actually switches.

✅ If this works, the progress-check goal is met.

## Step 6: Real water (only if step 5 worked and the team agrees)

1. Pump in the tank. Valve outlets into a **tray** first, not the plants.
2. Disconnect USB from the laptop. Power the ESP32 from the buck converter (VIN).
   (Or keep USB and leave the buck's 5V disconnected. Never both.)
3. Set `TEST_MODE = False` in `config.py`, save to the device.
4. Plug in the 12V adapter. Press the ESP32's **EN/RST** button to restart it.
5. Make one plant "dry" (probe in dry soil or air, but not reading 4095).
   Expected: valve opens → 0.5 s → pump runs (max 20 s) → pump stops → valve closes.
6. Try **💧 Water now** on the website with the PIN: the ESP32 waters within about 1 minute.
7. Done? **Unplug 12V**, set `TEST_MODE = True` again.

The ESP32 will not water the same plant again for 10 minutes (cooldown), and at most 6 times a day.

Note: with `TEST_MODE = False` the **watchdog** is on. If you press Stop in Thonny, the board
restarts by itself after about 2 minutes and `main.py` runs again. To really stop: unplug
the 12V adapter and the ESP32's power.

## Demo script for the guide (3 minutes)

1. "This is live data from our ESP32." Point to the 3 cards and "Last reading … s ago".
2. "Each decision has a rule and a reason." Show one card's rule (e.g. R5 Soil dry).
3. "If a sensor fails, we don't water." Pull a probe out → **Check sensor**.
4. "It checks the weather." Point to rain chance; explain R4 (rain coming = skip).
5. "Honest AI numbers." Scroll to the model section: 85.4% accuracy, High recall only 28%,
   which is why the soil rules do the safety work.
6. "Talk to your plant." Ask "How are you?" in Hindi or Marathi, then "What if the soil was 10%?"
   Point to the **proof card** and the **Simulation** label.
7. If anything fails: switch to **DEMO MODE** (button at the top) and explain that the
   readings are simulated but the rules and model are real.

## If something goes wrong

| Problem | Fix |
|---|---|
| Thonny can't find the board | Try another USB cable (data cable), close other serial apps, press EN |
| `WiFi: not connected` | Hotspot name/password in config.py, hotspot on 2.4 GHz, phone close by |
| `server error: server HTTP 401` | DEVICE_KEY in config.py ≠ Vercel's DEVICE_KEY |
| `server error: server HTTP 503` | DEVICE_KEY not set in Vercel, or forgot to redeploy |
| Website stays "ESP32 offline" | Check you're on LIVE (not DEMO); check the Thonny log for server errors |
| Soil always 4095 / Check sensor | AO wire, GND, VCC must be 3V3; dip in water to test |
| Soil % looks backwards (wet = 0%) | DRY_RAW and WET_RAW swapped in config.py |
| Board restarts when a valve switches | Missing diode, or weak 12V supply |
| Storage error on the website | Supabase paused (Restore it) or wrong SUPABASE_* values |
