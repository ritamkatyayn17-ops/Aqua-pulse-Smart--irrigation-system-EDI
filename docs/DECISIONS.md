# Decisions log

Choices made while building AquaPulse without stopping for questions. Each one
picks the simple, safe option. Change any of them later if you disagree.

## Stage 1: Backend

1. **Pins follow the real hardware, not the old plan.** Soil 1/2/3 = GPIO 34/35/32,
   DHT11 = 4, valves = 16/17/18, pump = 19. Soil sensors are always powered from 3V3
   (the GPIO 25/26/27 power idea is dropped for now).
2. **Raw value checks.** Raw ≥ 4090 or ≤ 20 means "check sensor" (rule R1) and that
   plant is never watered automatically. Only that plant is affected. The ESP32 sends
   both the raw value and the %, and the server checks the raw value itself.
3. **20-second maximum per watering**, enforced on the server *and* on the ESP32.
   Watering time by AI need: High 20 s, Medium 15 s, Low 10 s, top-up 10 s.
4. **10-minute cooldown per plant** (rule R2) so water can soak in before the sensor
   is trusted again. The server counts both its own "water" decisions and the
   watering the ESP32 reports.
5. **Rainfall fix.** The dataset's `Rainfall_mm` goes from 0.38 to 1999 mm. That can
   only be seasonal or yearly rainfall, not 6 hours of rain. Feeding the forecast
   (usually 0-10 mm) into the model would make every day look like a desert. So:
   - the **model** gets a fixed seasonal value: `SEASONAL_RAINFALL_MM` if set,
     otherwise the dataset median (about 1013 mm);
   - the **6-hour forecast** is used only by rule R4 ("rain coming, skip").
   - When the friend confirms the unit, set `SEASONAL_RAINFALL_MM` to your area's value.
6. **DHT11 sanity checks.** Humidity outside 20-90% or temperature outside 0-50°C is
   treated as unreliable: the server uses Open-Meteo's value instead and shows a note.
   (The video showed 16%, so this applies right now.)
7. **Critically dry (< 15%) still waters even if rain is coming**, but only with a
   healthy sensor reading.
8. **Storage:** Supabase when `SUPABASE_URL` + `SUPABASE_SECRET_KEY` are set; a local
   file (`.data/store.json`, git-ignored) on the laptop; memory on Vercel without
   Supabase (works, but forgets on restarts). The secret key is used only in
   `server/storage.js` and goes only in the `apikey` header, as Supabase's docs require.
9. **Row level security ON with no policies**, plus `revoke all` from the public roles,
   so the public key can't read anything. Only the server can.
10. **Online, a missing `DEVICE_KEY` blocks readings** (503) instead of accepting
    anyone's data. On the laptop it's optional, to make testing easy.
11. **Weather is cached for 10 minutes** to stay well inside Open-Meteo's free limits.
    If it fails, decisions still work: R4 is skipped and DHT11 values are used.
12. **Folder named `server/`, not `lib/`**, because the Python `.gitignore` ignores
    `lib/`, which would silently keep the code off GitHub and Vercel.
13. **Placeholder plants** "Plant 1/2/3" growing Wheat/Maize/Rice (the dataset only
    knows Wheat, Maize, Rice, Cotton, Potato and Sugarcane). Change them in `server/config.js`.
