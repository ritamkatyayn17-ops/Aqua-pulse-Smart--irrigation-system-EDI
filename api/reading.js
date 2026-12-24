// POST /api/reading - called by the ESP32 every minute.
//
// Request (JSON), header "x-device-key: <DEVICE_KEY>":
//   { "soil": [42.5, null, 55.1],        moisture % per plant (null if the ESP32 saw a fault)
//     "raw":  [2100, 4095, 1800],         raw ADC 0-4095 per plant (used for fault checks)
//     "temperature": 29.0, "humidity": 61, // DHT11
//     "actions": [ {"zone":1,"seconds":15,"source":"auto"} ],  what it watered since last time
//     "test_mode": true }
//
// Response: { ok, nextCheckSeconds, zones:[{id, water, seconds, rule, reason, ...}], manual:[{zone, seconds}] }
// The ESP32 waters zones ONE AT A TIME and still applies its own safety limits.

import { evaluate, getCachedWeather } from '../server/engine.js';
import { getStore } from '../server/storage.js';
import { RULES, MANUAL } from '../server/config.js';
import { getBody, safeEqual, methodNotAllowed, noStore } from '../server/http.js';

export default async function handler(req, res) {
  noStore(res);
  if (req.method !== 'POST') return methodNotAllowed(res, 'POST');

  const deviceKey = process.env.DEVICE_KEY;
  if (!deviceKey && process.env.VERCEL) {
    return res.status(503).json({ ok: false, error: 'DEVICE_KEY is not set on the server (see docs/MY_TASKS.md)' });
  }
  if (deviceKey && !safeEqual(req.headers['x-device-key'], deviceKey)) {
    return res.status(401).json({ ok: false, error: 'Wrong or missing device key' });
  }

  const body = getBody(req);
  if (!body || (!Array.isArray(body.soil) && !Array.isArray(body.raw))) {
    return res.status(400).json({ ok: false, error: 'Body must include "soil" and/or "raw" arrays for the 3 plants' });
  }
  const reading = {
    soil: arr3(body.soil), raw: arr3(body.raw),
    temperature: numOrNull(body.temperature), humidity: numOrNull(body.humidity),
    test_mode: !!body.test_mode, fw: String(body.fw ?? '').slice(0, 20),
  };
  const actions = Array.isArray(body.actions) ? body.actions.slice(0, 10)
    .filter(a => [1, 2, 3].includes(Number(a?.zone)))
    .map(a => ({ zone: Number(a.zone), seconds: Math.min(Number(a.seconds) || 0, 60), source: a.source,
      test_mode: !!body.test_mode })) : [];

  const store = getStore();
  const { value: weather, error: weatherError } = await getCachedWeather();

  let lastWaterTimes = {}, storageError = null;
  try { lastWaterTimes = await store.getLastWaterTimes(); } catch (err) { storageError = err.message; }
  // Actions the ESP32 reports right now also count for the cooldown.
  const nowIso = new Date().toISOString();
  for (const a of actions) if (a.seconds > 0) lastWaterTimes[a.zone] = nowIso;

  let result;
  try {
    result = await evaluate(reading, { weather, lastWaterTimes });
  } catch (err) {
    return res.status(500).json({ ok: false, error: `Could not run the model: ${err.message}` });
  }

  let manual = [];
  try {
    await store.saveReading({ reading, weather, decisions: result.zones, actions });
    manual = (await store.takeCommands()).map(c => ({ zone: c.zone, seconds: Math.min(c.seconds, MANUAL.maxSeconds) }));
  } catch (err) { storageError = err.message; }

  return res.status(200).json({
    ok: true,
    time: nowIso,
    nextCheckSeconds: RULES.nextCheckSeconds,
    used: result.used,
    airNotes: result.airNotes,
    weather, weatherError,
    storage: store.kind, storageError,
    zones: result.zones.map(z => ({ id: z.id, water: z.water, seconds: z.seconds, status: z.status, rule: z.rule,
      need: z.need, soil: z.soil, reason: z.reason })),
    manual,
  });
}

function numOrNull(v) { const n = Number(v); return v === null || v === undefined || v === '' || !Number.isFinite(n) ? null : n; }
function arr3(a) { return Array.isArray(a) ? [0, 1, 2].map(i => numOrNull(a[i])) : [null, null, null]; }
