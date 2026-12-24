// Run: npm test
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { checkSoil, checkAir } from '../server/sensors.js';
import { decideZone } from '../server/decide.js';
import { evaluate, primeWeatherForTests, getModel } from '../server/engine.js';
import { parseRecords, createModel, FEATURES, NUMERIC } from '../server/predict.js';
import { LocalStore, SupabaseStore, setStoreForTests } from '../server/storage.js';
import { ZONES, RULES } from '../server/config.js';
import reading from '../api/reading.js';
import { fakeReq, fakeRes, WEATHER_DRY, WEATHER_RAIN } from './helpers.js';

const zone = ZONES[0];
const pred = label => ({ label, confidence: 80 });
const goodSoil = p => checkSoil(2000, p);

test('raw 4095 and near-0 are "check sensor", never 0% moisture', () => {
  for (const raw of [4095, 4092, 0, 5]) {
    const s = checkSoil(raw, 0);
    assert.equal(s.ok, false, `raw ${raw} should be a fault`);
    assert.equal(s.percent, null);
  }
  assert.equal(checkSoil(2000, 40).ok, true);
  assert.equal(checkSoil(2000, null).ok, false);
  assert.equal(checkSoil(null, 140).ok, false);
});

test('a faulty sensor never waters, even when the % says 0', () => {
  const d = decideZone({ zone, soil: checkSoil(4095, 0), prediction: pred('High'), weather: WEATHER_DRY });
  assert.equal(d.water, false);
  assert.equal(d.rule, 'R1');
  assert.equal(d.status, 'check_sensor');
});

test('critically dry waters at most 20 s, even if rain is coming', () => {
  const d = decideZone({ zone, soil: goodSoil(8), prediction: pred('High'), weather: WEATHER_RAIN });
  assert.equal(d.water, true);
  assert.equal(d.rule, 'R3');
  assert.ok(d.seconds <= 20);
});

test('rain coming skips a dry-ish plant', () => {
  const d = decideZone({ zone, soil: goodSoil(25), prediction: pred('High'), weather: WEATHER_RAIN });
  assert.equal(d.water, false);
  assert.equal(d.rule, 'R4');
});

test('cooldown: no watering again within 10 minutes', () => {
  const now = new Date('2026-12-28T10:00:00Z');
  const d = decideZone({ zone, soil: goodSoil(10), prediction: pred('High'), weather: WEATHER_DRY,
    lastWateredAt: '2026-12-28T09:55:00Z', now });
  assert.equal(d.water, false);
  assert.equal(d.rule, 'R2');
  const later = decideZone({ zone, soil: goodSoil(10), prediction: pred('High'), weather: WEATHER_DRY,
    lastWateredAt: '2026-12-28T09:45:00Z', now });
  assert.equal(later.water, true);
});

test('every decision is capped at 20 seconds', () => {
  assert.equal(RULES.maxSeconds, 20);
  for (const p of [5, 12, 20, 29, 35, 50]) {
    for (const label of ['Low', 'Medium', 'High']) {
      const d = decideZone({ zone, soil: goodSoil(p), prediction: pred(label), weather: WEATHER_DRY });
      assert.ok(d.seconds >= 0 && d.seconds <= 20);
      if (!d.water) assert.equal(d.seconds, 0);
    }
  }
});

test('one bad sensor does not stop the other plants', async () => {
  const r = await evaluate({ soil: [10, null, 50], raw: [3200, 4095, 2000], temperature: 30, humidity: 55 },
    { weather: WEATHER_DRY });
  assert.equal(r.zones[0].water, true);
  assert.equal(r.zones[1].status, 'check_sensor');
  assert.equal(r.zones[2].rule, 'R7');
});

test('the model gets seasonal rainfall, never the 6-hour forecast', async () => {
  const model = await getModel();
  const r = await evaluate({ soil: [40, 40, 40], raw: [2000, 2000, 2000], temperature: 30, humidity: 55 },
    { weather: { ...WEATHER_RAIN, rainNext6hMm: 3 } });
  assert.equal(r.used.seasonalRainfallMm, Math.round(model.medianRainfall));
  assert.ok(r.used.seasonalRainfallMm > 500, 'seasonal value should be in the dataset range, not ~3 mm');
});

test('DHT11 humidity 16% is replaced by the weather humidity and flagged', () => {
  const a = checkAir(30, 16, WEATHER_DRY);
  assert.equal(a.humidity, 55);
  assert.equal(a.humiditySource, 'weather');
  assert.ok(a.notes.length === 1);
  const b = checkAir(30, 60, WEATHER_DRY);
  assert.equal(b.humidity, 60);
  assert.equal(b.humiditySource, 'sensor');
});

test('fast top-K predict gives the same answers as a full sort', () => {
  const records = parseRecords(readFileSync('irrigation_dataset.csv', 'utf8'));
  const model = createModel(records);
  const ranges = {};
  for (const k of NUMERIC) { const v = records.map(r => r[k]); ranges[k] = Math.max(...v) - Math.min(...v) || 1; }
  const naive = input => {
    const n = records.map(r => {
      let d = 0;
      for (const k of FEATURES) d += NUMERIC.has(k) ? Math.abs(input[k] - r[k]) / ranges[k] : (input[k] !== r[k] ? 1 : 0);
      return { label: r.Irrigation_Need, d };
    }).sort((a, b) => a.d - b.d).slice(0, 7);
    const v = {}; for (const x of n) v[x.label] = (v[x.label] || 0) + 1 / (x.d + 0.05);
    return Object.keys(v).sort((a, b) => v[b] - v[a])[0];
  };
  for (const r of records.filter((_, i) => i % 400 === 0)) {
    assert.equal(model.predict(r).label, naive(r));
  }
});

test('POST /api/reading: decisions, storage and device key', async () => {
  primeWeatherForTests(WEATHER_DRY);
  const store = new LocalStore();
  setStoreForTests(store);
  process.env.DEVICE_KEY = 'test-key';

  const noKey = fakeRes();
  await reading(fakeReq({ body: { soil: [10, 10, 10] } }), noKey);
  assert.equal(noKey.statusCode, 401);

  const res = fakeRes();
  await reading(fakeReq({ headers: { 'x-device-key': 'test-key' },
    body: { soil: [10, null, 60], raw: [3200, 4095, 1700], temperature: 30, humidity: 16, test_mode: true } }), res);
  assert.equal(res.statusCode, 200);
  assert.equal(res.body.zones.length, 3);
  assert.equal(res.body.zones[0].water, true);
  assert.equal(res.body.zones[1].status, 'check_sensor');
  assert.equal(res.body.used.humiditySource, 'weather');
  const latest = await store.getLatest();
  assert.equal(latest.decisions.length, 3);

  // Second reading straight after: plant 1 must now be cooling down.
  const res2 = fakeRes();
  await reading(fakeReq({ headers: { 'x-device-key': 'test-key' },
    body: { soil: [10, null, 60], raw: [3200, 4095, 1700], temperature: 30, humidity: 50,
      actions: [{ zone: 1, seconds: 20, source: 'auto' }] } }), res2);
  assert.equal(res2.body.zones[0].rule, 'R2');

  delete process.env.DEVICE_KEY;
  process.env.VERCEL = '1';
  const res3 = fakeRes();
  await reading(fakeReq({ body: { soil: [10, 10, 10] } }), res3);
  assert.equal(res3.statusCode, 503, 'online, a missing DEVICE_KEY must block readings');
  delete process.env.VERCEL;
});

test('Supabase store sends the secret key only in the apikey header', async () => {
  const calls = [];
  const fakeFetch = async (url, opts) => {
    calls.push({ url, opts });
    return { ok: true, status: 200, json: async () => [{ id: 7 }], text: async () => '' };
  };
  const s = new SupabaseStore('https://x.supabase.co/', 'sb_secret_abc', fakeFetch);
  await s.saveReading({ reading: { temperature: 30 }, weather: null,
    decisions: [{ id: 1, soil: 20, raw: 2000, status: 'water', rule: 'R5', water: true, seconds: 15, need: 'Medium', reason: 'x' }],
    actions: [] });
  assert.equal(calls[0].url, 'https://x.supabase.co/rest/v1/readings');
  assert.equal(calls[0].opts.headers.apikey, 'sb_secret_abc');
  assert.equal(calls[0].opts.headers.Authorization, undefined);
  const legacy = new SupabaseStore('https://x.supabase.co', 'eyJhbGciOi.legacy', fakeFetch);
  assert.equal(legacy.headers.Authorization, 'Bearer eyJhbGciOi.legacy');
});
