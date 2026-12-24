// GET /api/status         -> live data: latest ESP32 reading + decisions + weather
// GET /api/status?demo=1  -> DEMO MODE: simulated sensor readings run through the
//                            real model and rules (never saved, clearly labelled)

import { evaluate, getCachedWeather } from '../server/engine.js';
import { getStore } from '../server/storage.js';
import { checkAir } from '../server/sensors.js';
import { RULE_NAMES } from '../server/decide.js';
import { ZONES, RULES } from '../server/config.js';
import { methodNotAllowed, noStore } from '../server/http.js';

export default async function handler(req, res) {
  noStore(res);
  if (req.method !== 'GET') return methodNotAllowed(res, 'GET');
  const demo = ['1', 'true'].includes(String(req.query?.demo ?? new URL(req.url || '/', 'http://x').searchParams.get('demo')));
  const { value: weather, error: weatherError } = await getCachedWeather();
  try {
    const body = demo ? await demoStatus(weather) : await liveStatus(weather);
    return res.status(200).json({ ok: true, ...body, weather, weatherError,
      manualEnabled: !demo && !!process.env.WATER_PIN, chatEnabled: !!process.env.GEMINI_API_KEY,
      zonesConfig: ZONES.map(z => ({ id: z.id, name: z.name, crop: z.crop, stage: z.stage })) });
  } catch (err) {
    return res.status(500).json({ ok: false, error: err.message });
  }
}

export async function liveStatus(weather) {
  const store = getStore();
  let latest = null, storageError = null;
  try { latest = await store.getLatest(); } catch (err) { storageError = err.message; }
  const lastSeen = latest?.reading?.created_at ?? null;
  const ageSeconds = lastSeen ? Math.round((Date.now() - new Date(lastSeen)) / 1000) : null;
  const p = latest?.reading?.payload ?? {};
  const air = latest ? checkAir(p.temperature, p.humidity, weather) : null;
  return {
    mode: 'live', demo: false, time: new Date().toISOString(), storage: store.kind, storageError,
    device: { lastSeen, ageSeconds, online: ageSeconds !== null && ageSeconds <= RULES.offlineAfterSeconds,
      testMode: !!latest?.reading?.test_mode, fw: p.fw ?? null },
    air: air && { temperature: air.temperature, humidity: air.humidity, tempSource: air.tempSource,
      humiditySource: air.humiditySource, sensorTemp: air.sensorTemp, sensorHumidity: air.sensorHumidity, notes: air.notes },
    zones: ZONES.map(z => {
      const d = latest?.decisions?.find(x => x.zone === z.id);
      if (!d) return { id: z.id, name: z.name, crop: z.crop, stage: z.stage, noData: true };
      return { id: z.id, name: z.name, crop: z.crop, stage: z.stage, soil: d.soil, raw: d.raw, status: d.status,
        rule: d.rule, ruleName: RULE_NAMES[d.rule] ?? d.rule, water: d.water, seconds: d.seconds, need: d.need,
        reason: d.reason, decidedAt: d.created_at };
    }),
  };
}

// Simulated but realistic: values drift slowly with the clock, plant 3 "loses"
// its sensor now and then so the warning can be shown. Real model + real rules.
export function demoReading(now = Date.now()) {
  const t = now / 60000;                                   // minutes
  const wave = (period, phase, lo, hi) => lo + (hi - lo) * (0.5 + 0.5 * Math.sin((2 * Math.PI * t) / period + phase));
  const soil = [wave(30, 0, 12, 55), wave(45, 2, 25, 65), wave(25, 4, 20, 60)].map(v => Math.round(v * 10) / 10);
  const raw = soil.map(p => Math.round(3500 - p * 21));
  const faulty = Math.floor(t) % 10 >= 7;                  // 3 minutes in every 10
  if (faulty) { raw[2] = 4095; soil[2] = null; }
  return { soil, raw, temperature: Math.round(wave(60, 1, 26, 33) * 10) / 10, humidity: Math.round(wave(80, 3, 40, 70)) };
}

export async function demoStatus(weather) {
  const reading = demoReading();
  const result = await evaluate(reading, { weather });
  const air = checkAir(reading.temperature, reading.humidity, weather);
  return {
    mode: 'demo', demo: true, time: new Date().toISOString(), storage: 'none (demo)',
    device: { lastSeen: new Date().toISOString(), ageSeconds: 0, online: true, testMode: true, fw: 'demo' },
    air: { temperature: air.temperature, humidity: air.humidity, tempSource: air.tempSource,
      humiditySource: air.humiditySource, sensorTemp: air.sensorTemp, sensorHumidity: air.sensorHumidity, notes: air.notes },
    zones: result.zones.map(z => ({ ...z, stage: ZONES.find(c => c.id === z.id)?.stage, decidedAt: new Date().toISOString() })),
  };
}
