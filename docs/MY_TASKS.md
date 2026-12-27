# My tasks (only I can do these)

Everything is built and tested on the laptop. These steps need your accounts,
your keys, or your decision. Do them in order. All services are **free**: never
add a credit card or enable billing anywhere.

Time needed: about 45 minutes.

---

## 1. Look at the work, then push the branch (5 min)

The work is on the branch `feature/aquapulse-full-build`, one commit per stage. Nothing has been pushed.

```sh
git log --oneline main..feature/aquapulse-full-build   # see the 6 commits
python3 tools/run_all_checks.py                        # everything should pass
git push -u origin feature/aquapulse-full-build
```

Vercel automatically makes a **preview** link for the branch (Vercel → your project →
Deployments). Test there first. When happy, merge into `main` on GitHub (Pull request →
Merge); that updates **aquapulse-phi.vercel.app**.

## 2. Supabase: the database (10 min)

1. Go to https://supabase.com → **Start your project** → sign in with GitHub.
2. **New project** → name `aquapulse`, choose a strong database password (save it
   somewhere private), region **Mumbai (ap-south-1)** if offered, plan **Free**.
3. Wait until it says the project is ready.
4. Left menu → **SQL Editor** → **New query** → paste ALL of `supabase/schema.sql` → **Run**.
   It should say "Success. No rows returned".
5. Left menu → **Project Settings** → **API Keys** (or **Data API**):
   - copy the **Project URL** (looks like `https://abcdefgh.supabase.co`) → this is `SUPABASE_URL`
   - copy the **secret** key (starts with `sb_secret_`) → this is `SUPABASE_SECRET_KEY`.
     If you only see "service_role" (older projects), use that one.
6. Never use the secret key in the website or the ESP32. Only in Vercel settings and `.env`.

Note: free Supabase projects can be **paused after about a week with no activity**. If the
dashboard shows a storage error after a break, open Supabase and press **Restore**.

## 3. Gemini: the plant chat (5 min)

1. Go to https://aistudio.google.com → sign in → **Get API key** → **Create API key**.
2. Copy it → this is `GEMINI_API_KEY`.
3. Don't set up billing. The free tier is enough for the project.
4. The free tier has daily limits, and Google may use free-tier prompts to improve its
   products. The chat only sends plant readings.

Without this key the chat still works, with simple answers (labelled "AI unavailable").

## 4. Vercel settings (10 min)

Vercel → project → **Settings** → **Environment Variables**. Add each one for
**Production and Preview**:

| Name | Value |
|---|---|
| `FARM_LAT` | your college's latitude (Google Maps → right-click the spot → click the numbers to copy) |
| `FARM_LON` | longitude |
| `DEVICE_KEY` | **already made**: copy it from the `.env` file on this laptop |
| `WATER_PIN` | **already made** (6 digits): copy it from `.env`. Tell only your team |
| `IP_HASH_SALT` | **already made**: copy it from `.env` |
| `SUPABASE_URL` | from step 2 |
| `SUPABASE_SECRET_KEY` | from step 2 |
| `GEMINI_API_KEY` | from step 3 |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` |

Then **Deployments** → latest → **⋯** → **Redeploy** (settings only apply to new deploys).

## 5. Check it online (5 min)

1. Open `https://aquapulse-phi.vercel.app/api/status`. You should see `"ok": true` and `"storage": "supabase"`.
2. From the project folder, pretend to be the ESP32 against the real site:
   ```sh
   python3 tools/simulate_device.py --url https://aquapulse-phi.vercel.app/api/reading --ticks 3
   ```
   The dashboard should show the readings within 15 seconds. **Then delete the test data**
   so Monday starts clean: Supabase → SQL Editor → `delete from readings; delete from waterings;`
3. Open the site on your phone → Chrome menu → **Install app** (iPhone: Share → **Add to Home Screen**).
4. Open a plant → **Talk to me** → ask "How are you?" and "What if the soil was 10%?".

## 6. Your laptop `.env` (1 min)

Already created (git-ignored) with a random `DEVICE_KEY`, `WATER_PIN` and `IP_HASH_SALT`.
Open it and add the same `FARM_LAT`/`FARM_LON`, Supabase and Gemini values you put in Vercel.
To run the site on your laptop: `python3 tools/local_server.py` → http://localhost:3000

## 7. ESP32 settings (before Monday)

Edit `firmware/config.py` (git-ignored, so your passwords stay private):

- `WIFI_SSID` / `WIFI_PASSWORD`: the **phone hotspot** you'll use on Monday
- `SERVER_URL = "https://aquapulse-phi.vercel.app/api/reading"`
- `DEVICE_KEY`: already filled in, and it matches `.env`. Don't change it unless you change it in Vercel too
- leave `TEST_MODE = True`

## 8. Questions to settle

- **Plant names and crops:** ask your friend, then edit `ZONES` in `backend/config.py`
  (crop must be Wheat, Maize, Rice, Cotton, Potato or Sugarcane, or the AI can't match it).
- **Rainfall unit:** ask your friend what `Rainfall_mm` in the dataset means (seasonal? yearly?).
  If seasonal, set `SEASONAL_RAINFALL_MM` in Vercel to your area's typical value.
- **Where the 99.8% came from:** the training code is missing (`main.py` and
  `agent_train.py` are empty). The website now shows our own measured 85.4%.
- **Fold 5 metric:** Macro F1 equals Balanced accuracy exactly; probably a copy-paste error.

## 9. Message the hardware team

The earlier WhatsApp message had **old pins**. Send this correction:

> Pin update for AquaPulse 🔧 Soil sensors: Plant 1 → GPIO 34, Plant 2 → GPIO 35, Plant 3 → GPIO 32. Sensor VCC → **3V3 pin, never 5V**. DHT11 → GPIO 4. Relays: IN1/IN2/IN3 (valves) → GPIO 16/17/18, IN4 (pump) → GPIO 19. Please dip each soil probe in a glass of water and check the number drops from 4095. Bring a phone hotspot on Monday 👍

## 10. Optional: Wokwi

Try `firmware/` in the free simulator: see `firmware/wokwi/README.md` (needs step 1 done first).
