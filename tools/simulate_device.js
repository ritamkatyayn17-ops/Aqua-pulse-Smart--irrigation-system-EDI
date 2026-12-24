// Fake ESP32: behaves like firmware/main.py so the backend and dashboard can be
// tested before the hardware is ready.
//
//   1. Terminal 1:  npm run local
//   2. Terminal 2:  npm run simulate
//
// Options:
//   --url https://aquapulse-phi.vercel.app/api/reading   (default: http://localhost:3000/api/reading)
//   --ticks 12      number of readings          --delay 1000   ms between readings
//   --key ABC       device key (default: DEVICE_KEY from .env)
//   --fault 2       make plant 2's sensor read 4095 (unplugged) to test "check sensor"
//
// Soil slowly dries; when the server says water, the fake plant gets wetter.

import { readFileSync } from 'node:fs';

const argv = process.argv.slice(2);
const opt = (name, def) => { const i = argv.indexOf(`--${name}`); return i >= 0 ? argv[i + 1] : def; };
let envKey = process.env.DEVICE_KEY || '';
if (!envKey) {
  try {
    const m = readFileSync(new URL('../.env', import.meta.url), 'utf8').match(/^DEVICE_KEY=(.*)$/m);
    if (m) envKey = m[1].trim();
  } catch { /* no .env */ }
}
const URL_ = opt('url', 'http://localhost:3000/api/reading');
const TICKS = Number(opt('ticks', 12));
const DELAY_MS = Number(opt('delay', 1000));
const KEY = opt('key', envKey);
const FAULT = Number(opt('fault', 0));

// Same conversion as the ESP32: raw ADC -> % using dry/wet calibration.
const DRY_RAW = 3500, WET_RAW = 1400;
const toRaw = pct => Math.round(DRY_RAW - (pct / 100) * (DRY_RAW - WET_RAW));

const soil = [55, 34, 22];          // starting moisture %
const dryRate = [3, 4, 2.5];        // % lost per tick
const WET_PER_SECOND = 1.2;         // % gained per second of watering
const MAX_SECONDS = 20;             // the ESP32's own cap

const sleep = ms => new Promise(r => setTimeout(r, ms));
const round = v => Math.round(v * 10) / 10;
let actions = [];

console.log(`Fake ESP32 -> ${URL_}${FAULT ? `  (plant ${FAULT} sensor unplugged)` : ''}\n`);

for (let t = 1; t <= TICKS; t++) {
  const raw = soil.map((p, i) => (FAULT === i + 1 ? 4095 : toRaw(p)));
  const reading = {
    soil: soil.map((p, i) => (FAULT === i + 1 ? null : round(p))),
    raw,
    temperature: round(27 + Math.random() * 6),
    humidity: round(45 + Math.random() * 20),
    actions, test_mode: true, fw: 'simulator',
  };

  let data;
  try {
    const response = await fetch(URL_, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(KEY && { 'x-device-key': KEY }) },
      body: JSON.stringify(reading),
      signal: AbortSignal.timeout(15000),
    });
    data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.error || `HTTP ${response.status}`);
  } catch (err) {
    console.log(`Tick ${t}: server problem (${err.message}) - the real ESP32 would use its offline rule here.\n`);
    soil.forEach((_, i) => { soil[i] = Math.max(5, soil[i] - dryRate[i]); });
    await sleep(DELAY_MS);
    continue;
  }

  if (t === 1) {
    const w = data.weather;
    console.log(w ? `Weather: ${w.temperatureC}°C, ${w.humidity}% humidity, wind ${w.windKmh} km/h, `
      + `rain next 6 h ${w.rainNext6hMm} mm (${w.rainChanceNext6h}% chance)`
      : `Weather unavailable: ${data.weatherError}`);
    console.log(`Storage: ${data.storage}${data.storageError ? ` (ERROR: ${data.storageError})` : ''}\n`);
  }

  console.log(`Tick ${t}  temp ${reading.temperature}°C  humidity ${reading.humidity}%`);
  actions = [];
  const todo = [...data.zones.filter(z => z.water).map(z => ({ zone: z.id, seconds: z.seconds, source: 'auto' })),
    ...(data.manual || []).map(m => ({ ...m, source: 'manual' }))];
  for (const z of data.zones) {
    const action = z.water ? `WATER ${z.seconds}s` : 'skip';
    console.log(`  Plant ${z.id}  soil ${String(z.soil ?? '--').padStart(5)}%  ${z.rule} `
      + `-> ${action.padEnd(9)} ${z.reason}`);
  }
  for (const m of data.manual || []) console.log(`  Manual "Water now": plant ${m.zone} for ${m.seconds}s`);

  // Water one plant at a time, capped like the real device.
  for (const a of todo) {
    const secs = Math.min(a.seconds, MAX_SECONDS);
    if (FAULT !== a.zone) soil[a.zone - 1] = Math.min(80, soil[a.zone - 1] + secs * WET_PER_SECOND);
    actions.push({ zone: a.zone, seconds: secs, source: a.source });
  }
  soil.forEach((_, i) => { soil[i] = Math.max(5, soil[i] - dryRate[i]); });
  console.log('');
  await sleep(DELAY_MS);
}
