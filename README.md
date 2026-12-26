# AquaPulse Smart Irrigation

ESP32 (MicroPython) + soil sensors + one pump with three valves, a Vercel website that
checks the weather and an AI model before watering, a live dashboard / phone app, and
"Talk to your plant". Everything uses free services.

**Live site:** https://aquapulse-phi.vercel.app (add `?demo=1` for DEMO MODE)

## Start here

| Document | For |
|---|---|
| [docs/EXPLAIN.md](docs/EXPLAIN.md) | How it all works, plus 15 viva questions and answers |
| [docs/MY_TASKS.md](docs/MY_TASKS.md) | Accounts, keys, push and deploy steps |
| [docs/MONDAY.md](docs/MONDAY.md) | Upload, calibrate, test without and with 12V, demo script |
| [docs/wiring.md](docs/wiring.md) | Pins and wiring for the hardware team |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Every design choice and why |

## Folders

```
api/          Vercel endpoints: reading (ESP32), status (dashboard), water (Water now), chat
server/       shared logic: model, rules, sensor checks, weather, storage, Gemini
firmware/     ESP32 MicroPython: main.py, test_hardware.py, config.example.py, wokwi/
supabase/     schema.sql (tables + row level security)
tools/        local server, fake ESP32, cross-validation, secret scan
tests/        automated tests (Node + Python)
index.html    dashboard (app.js, chat.js, styles.css, sw.js, manifest, icons/)
planner.html  the original planner page
data/         knn_cv.json (honest 5-fold results of our model)
```

## Run it on a laptop (needs Node 18+ and Python 3)

```sh
cp .env.example .env      # optional: fill in keys (works without them)
npm run local             # website + API on http://localhost:3000
npm run simulate          # in a second terminal: a fake ESP32 sends readings
npm run test:all          # every test + secret scan
npm run cv                # re-run the 5-fold cross-validation
```

No packages to install: the backend uses only Node's built-in modules.

## Deploy

Push to GitHub; Vercel deploys automatically (no build step). Set the environment
variables listed in `.env.example` in Vercel. See [docs/MY_TASKS.md](docs/MY_TASKS.md).
