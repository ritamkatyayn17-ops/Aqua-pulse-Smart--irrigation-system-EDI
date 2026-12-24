import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import status, { demoReading } from '../api/status.js';
import water from '../api/water.js';
import reading from '../api/reading.js';
import { LocalStore, setStoreForTests } from '../server/storage.js';
import { primeWeatherForTests } from '../server/engine.js';
import { fakeReq, fakeRes, WEATHER_DRY } from './helpers.js';

test('status: live mode with no data says offline, no fake numbers', async () => {
  setStoreForTests(new LocalStore());
  primeWeatherForTests(WEATHER_DRY);
  const res = fakeRes();
  await status(fakeReq({ method: 'GET' }), res);
  assert.equal(res.body.ok, true);
  assert.equal(res.body.demo, false);
  assert.equal(res.body.device.online, false);
  assert.ok(res.body.zones.every(z => z.noData));
});

test('status: shows the latest real reading and marks the device online', async () => {
  const store = new LocalStore();
  setStoreForTests(store);
  primeWeatherForTests(WEATHER_DRY);
  await reading(fakeReq({ body: { soil: [10, null, 50], raw: [3200, 4095, 2400], temperature: 30, humidity: 16, test_mode: true } }), fakeRes());
  const res = fakeRes();
  await status(fakeReq({ method: 'GET' }), res);
  assert.equal(res.body.device.online, true);
  assert.equal(res.body.device.testMode, true);
  assert.equal(res.body.zones[0].water, true);
  assert.equal(res.body.zones[1].status, 'check_sensor');
  assert.equal(res.body.air.humiditySource, 'weather');
  assert.ok(res.body.air.notes.length > 0);
});

test('status demo: clearly labelled, uses real rules, never stored', async () => {
  const store = new LocalStore();
  setStoreForTests(store);
  primeWeatherForTests(WEATHER_DRY);
  const res = fakeRes();
  await status(fakeReq({ method: 'GET', query: { demo: '1' } }), res);
  assert.equal(res.body.demo, true);
  assert.equal(res.body.mode, 'demo');
  assert.equal(res.body.manualEnabled, false, 'no Water now in demo');
  assert.equal(res.body.zones.length, 3);
  assert.ok(res.body.zones.every(z => z.rule));
  assert.equal(await store.getLatest(), null, 'demo must not save anything');
  // demo includes a "check sensor" phase
  const faultMinute = Date.UTC(2026, 11, 28, 10, 7);
  assert.equal(demoReading(faultMinute).raw[2], 4095);
  assert.notEqual(demoReading(Date.UTC(2026, 11, 28, 10, 2)).raw[2], 4095);
});

test('water now: PIN checked on the server, attempts limited, command queued', async () => {
  const store = new LocalStore();
  setStoreForTests(store);
  delete process.env.WATER_PIN;
  let res = fakeRes();
  await water(fakeReq({ body: { zone: 1, pin: '1' } }), res);
  assert.equal(res.statusCode, 503, 'disabled when no PIN is configured');

  process.env.WATER_PIN = '4821';
  res = fakeRes();
  await water(fakeReq({ body: { zone: 9, pin: '4821' } }), res);
  assert.equal(res.statusCode, 400);
  res = fakeRes();
  await water(fakeReq({ body: { zone: 1, seconds: 60, pin: '4821' } }), res);
  assert.equal(res.statusCode, 400, 'more than 20 s refused');

  res = fakeRes();
  await water(fakeReq({ body: { zone: 2, seconds: 12, pin: '4821' } }), res);
  assert.equal(res.statusCode, 200);
  const cmds = await store.takeCommands();
  assert.deepEqual(cmds.map(c => [c.zone, c.seconds]), [[2, 12]]);

  for (let i = 0; i < 5; i++) {
    res = fakeRes();
    await water(fakeReq({ body: { zone: 1, pin: '0000' }, ip: '9.9.9.9' }), res);
    assert.equal(res.statusCode, 401);
  }
  res = fakeRes();
  await water(fakeReq({ body: { zone: 1, pin: '4821' }, ip: '9.9.9.9' }), res);
  assert.equal(res.statusCode, 429, 'locked out after 5 wrong PINs, even with the right one');
  res = fakeRes();
  await water(fakeReq({ body: { zone: 1, pin: '4821' }, ip: '5.5.5.5' }), res);
  assert.equal(res.statusCode, 200, 'other visitors are not locked out');
  delete process.env.WATER_PIN;
});

test('manual command reaches the ESP32 once, capped at 20 s', async () => {
  const store = new LocalStore();
  setStoreForTests(store);
  primeWeatherForTests(WEATHER_DRY);
  await store.addCommand({ zone: 3, seconds: 20, expiresAt: new Date(Date.now() + 60e3).toISOString() });
  await store.addCommand({ zone: 1, seconds: 5, expiresAt: new Date(Date.now() - 1000).toISOString() });
  const res = fakeRes();
  await reading(fakeReq({ body: { soil: [50, 50, 50], raw: [2400, 2400, 2400], temperature: 30, humidity: 50 } }), res);
  assert.deepEqual(res.body.manual, [{ zone: 3, seconds: 20 }], 'expired commands are dropped');
  const res2 = fakeRes();
  await reading(fakeReq({ body: { soil: [50, 50, 50], raw: [2400, 2400, 2400], temperature: 30, humidity: 50 } }), res2);
  assert.deepEqual(res2.body.manual, [], 'delivered only once');
});

test('dashboard escapes server text and has no secrets', () => {
  const app = readFileSync('app.js', 'utf8');
  assert.match(app, /const esc = /);
  assert.match(app, /esc\(z\.reason\)/, 'reason must be escaped');
  for (const f of ['index.html', 'app.js', 'styles.css', 'planner.html']) {
    const s = readFileSync(f, 'utf8');
    assert.ok(!/sb_secret_|SUPABASE_SECRET_KEY|GEMINI_API_KEY=|AIza[0-9A-Za-z_-]{20}/.test(s), `${f} must not contain keys`);
  }
});

test('the honest model numbers file exists and is not the 99.8%', () => {
  const cv = JSON.parse(readFileSync('data/knn_cv.json', 'utf8'));
  assert.ok(cv.mean.accuracy > 0.5 && cv.mean.accuracy < 0.99);
  assert.equal(cv.folds.length, 5);
});
