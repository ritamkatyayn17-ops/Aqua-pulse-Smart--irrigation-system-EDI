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
   `backend/storage.py` and goes only in the `apikey` header, as Supabase's docs require.
9. **Row level security ON with no policies**, plus `revoke all` from the public roles,
   so the public key can't read anything. Only the server can.
10. **Online, a missing `DEVICE_KEY` blocks readings** (503) instead of accepting
    anyone's data. On the laptop it's optional, to make testing easy.
11. **Weather is cached for 10 minutes** to stay well inside Open-Meteo's free limits.
    If it fails, decisions still work: R4 is skipped and DHT11 values are used.
12. **Folder named `backend/` (first `server/`), not `lib/`**, because the Python `.gitignore` ignores
    `lib/`, which would silently keep the code off GitHub and Vercel.
13. **Placeholder plants** "Plant 1/2/3" growing Wheat/Maize/Rice (the dataset only
    knows Wheat, Maize, Rice, Cotton, Potato and Sugarcane). Change them in `backend/config.py`.

## Stage 2: ESP32 (MicroPython)

14. **MicroPython, not Arduino C++**, because the board already runs MicroPython
    v1.29.0 in Thonny and you know Python. No libraries to install: `machine`, `dht`,
    `network` and `requests` are built in.
15. **`TEST_MODE = True` by default.** Relay pins are still set to OFF (that's always
    safe), but nothing is ever switched ON. `config.py` is git-ignored; `config.example.py` is the template.
16. **The ESP32 has its own limits**, which apply whatever the server says:
    20 s hard cap, 10 min cooldown per plant, 6 waterings per plant per 24 h,
    no automatic watering on a sensor fault, one plant at a time.
17. **"Water now" (manual) may run even with a sensor fault** (a person decided),
    but still capped at 20 s, at least 60 s apart, and inside the daily limit.
18. **Offline backup:** if WiFi or the server fails, water only plants below 20%
    with a healthy sensor, for 8 s. It retries the server every cycle and reports
    offline waterings next time it's online.
19. **Watchdog only when `TEST_MODE = False`.** Once started, the ESP32 watchdog can't be
    stopped, so pressing Stop in Thonny would reboot the board after 2 minutes. That's
    annoying while testing, so it's off in test mode.
20. **Median of 9 readings** per soil sensor, to ignore electrical spikes.
21. **Readings every 60 s** (the server can change this) so the website updates quickly
    for the demo. It can be raised to 300 s later to save power and data.
22. **Wokwi uses a DHT22, LEDs and knobs** because Wokwi has no DHT11 or soil sensor parts.

## Stage 3: Dashboard

23. **The old planner moved to `planner.html`** (kept, not deleted) and the new live
    dashboard is `index.html`. The planner's 99.8% table is now labelled as supplied
    metrics from a different model, with a link to the real numbers.
24. **Honest model numbers:** `python3 tools/cross_validate.py` runs stratified 5-fold cross-validation of
    our own KNN (ranges rebuilt from each training fold, seed 42) and saves
    `data/knn_cv.json`, which the dashboard shows. Result: **85.4% accuracy, 67.0%
    balanced accuracy, High recall 28.2%, High precision 81.0%**. Because High recall
    is low, the soil-moisture rules (R3/R5) do the real safety work and the AI need
    only sets the watering time.
25. **DEMO MODE** (`?demo=1` or the button in the header) makes up sensor readings that
    drift with the clock, including a "check sensor" phase for plant 3 for 3 minutes in
    every 10. They go through the real weather, model and rules. Demo data is never saved,
    and "Water now" is disabled in demo mode. A yellow banner says DEMO MODE.
26. **"ESP32 offline"** shows when no reading has arrived for 3 minutes (3 missed
    60-second checks).
27. **"Water now"** needs `WATER_PIN` on the server. The PIN is checked on the server only,
    5 wrong tries per visitor per 15 minutes, max 10 commands per visitor per hour,
    1-20 s. A command expires after 10 minutes and is delivered to the ESP32 only once.
    Visitors are identified by a salted hash of their IP, never the raw IP.
28. **No framework or build step:** plain HTML/CSS/JS, so Vercel serves it as-is and it's
    easy to explain.

## Stage 4: Talk to your plant

29. **Gemini model `gemini-3.5-flash-lite`** (free tier, stable, recommended by Google's
    model page for new projects in Dec 2026), through the **Interactions API**
    (`/v1beta/interactions`), which Google now recommends over the older `generateContent`.
    The model name lives in `GEMINI_MODEL` only. `store: false` is sent so Google doesn't
    keep the conversation for later retrieval. Free-tier prompts may be used by Google to
    improve its products, so the chat sends plant readings only.
30. **Our code owns the facts.** The server builds a FACTS object (soil, temperature,
    rain chance, decision, rule) and the **proof card** from its own data; Gemini only
    turns it into friendly words. The proof card is shown even when Gemini fails.
31. **"What if" = extract → check → simulate → explain.** Gemini (or, if it's down, a
    simple regex that understands English/Hindi/Marathi keywords) pulls out numbers. Our
    code rejects impossible values (e.g. soil 150%), runs the real `predict.py` +
    `decide.py`, and labels the result **Simulation**. Cooldown is ignored in simulations.
32. **No controls in chat.** The chat endpoint has no code path that queues watering or
    changes settings. The prompt also tells Gemini to point to the PIN-protected button.
    User text is marked as untrusted in the prompt.
33. **Limits:** 300 characters per message, 6 messages per minute and 60 per day per
    visitor. The "what if" extraction call only runs when the message looks like a
    question with numbers or "if", to save free quota.
34. **Fallback answers** in English, Hindi and Marathi are written by our code from the
    real data, labelled "Simple answer (AI unavailable)".
35. **Voice:** the browser's built-in speech recognition (mic button, shown only if the
    browser supports it) and speech synthesis (🔈/🔊 toggle). Typing always works.
    Hindi/Marathi voice depends on the phone's installed voices.
36. **No chat history is sent to Gemini.** Each question is answered from fresh readings,
    which keeps prompts small and avoids old numbers being repeated as if current.

## Stage 5: Phone app (PWA)

37. **Installable web app (PWA)**, not a store app: free, no developer account, the same
    code as the website. Android Chrome shows "Install app"; on iPhone use
    Share → "Add to Home Screen".
38. **Original icon:** a water drop with a leaf and a heartbeat-style "pulse" line, drawn
    as `icons/icon.svg` and exported to PNG (192, 512, maskable 512) with headless Chrome.
39. **Offline:** the app shell is cached so the app still opens. **Live data is never
    cached**: when offline, the app says "You are offline. Live readings need the
    internet" instead of showing old readings as if they were current.
40. **Checked in headless Chrome** (Pixel-sized phone emulation): no sideways scrolling,
    Chrome reports zero installability errors, the service worker activates, and with the
    server stopped the cached app opens with the offline message.

## Stage 6: Checks

41. **`python3 tools/run_all_checks.py`** runs every check: 45 Python tests (rules, storage, endpoints,
    chat, PWA, a sweep of 10,000+ rule combinations for unsafe watering), 17 firmware tests
    (fake pins, including 300 random server replies), the end-to-end firmware ↔ backend
    test over real HTTP, and the secret scan.
42. **Secret scan** (`python3 tools/check_secrets.py`) checks every publishable file and the git
    history for Supabase/Gemini keys, JWTs, filled-in env values, WiFi passwords and device
    keys, and confirms `.env`, `firmware/config.py` and `.data/` are git-ignored. It was
    tested with a planted fake key.
43. **`.vercelignore`** keeps tests, tools and firmware off the public website (they
    contain no secrets, but there's no reason to publish them).

## Python rewrite (26 Dec)

44. **Backend rewritten in Python** at the team's request (the ESP32 was already Python).
    Vercel runs each `api/*.py` file as a function with a `handler` class
    (`BaseHTTPRequestHandler`), per Vercel's docs. Only the standard library is used, so
    there is nothing to install and no `requirements.txt`. `.python-version` pins 3.12
    (Vercel's default). `vercel.json` sets `"framework": null` so the old empty root
    `main.py` is never mistaken for a Python web app.
45. **Same behaviour, proven:** the Python model gives exactly the same cross-validation
    results as the JavaScript one (85.4% accuracy, identical confusion matrix), and every
    old test was ported. The browser files (`index.html`, `app.js`, `chat.js`) are unchanged.
46. **Weather can never hold up a reading:** the Open-Meteo call has a hard 6-second limit
    (a slow DNS lookup can ignore normal timeouts); after that the decision is made without
    weather and the error is shown.
47. **HTTPS on a Mac:** Python from python.org has no certificate list of its own, so the
    backend falls back to the Mac's `/etc/ssl/cert.pem`. Certificates are still fully checked.
48. **Bad input never crashes an endpoint:** junk JSON values count as "missing", request
    bodies over 32 KB are refused, and errors return a short message, never a Python traceback.
