// Exhaustive sweep of the server rules: thousands of combinations, looking for
// any unsafe watering decision.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { checkSoil } from '../server/sensors.js';
import { decideZone } from '../server/decide.js';
import { ZONES } from '../server/config.js';

const raws = [0, 5, 20, 21, 500, 1400, 2000, 3000, 3500, 4089, 4090, 4095, null];
const percents = [null, -5, 0, 5, 14.9, 15, 25, 29.9, 30, 35, 39.9, 40, 70, 100, 101, NaN];
const labels = [null, 'Low', 'Medium', 'High'];
const weathers = [null,
  { rainChanceNext6h: 0, rainNext6hMm: 0 }, { rainChanceNext6h: 90, rainNext6hMm: 10 },
  { rainChanceNext6h: 59, rainNext6hMm: 50 }, { rainChanceNext6h: 100, rainNext6hMm: 1.9 }];
const now = new Date('2026-12-28T10:00:00Z');
const lastTimes = [null, '2026-12-28T09:59:30Z', '2026-12-28T09:50:01Z', '2026-12-28T09:49:59Z', '2026-12-28T11:00:00Z'];

test('no unsafe watering decision in any combination', () => {
  let count = 0, waters = 0;
  for (const zone of ZONES) for (const raw of raws) for (const p of percents) for (const label of labels)
    for (const weather of weathers) for (const last of lastTimes) {
      const soil = checkSoil(raw, p);
      const d = decideZone({ zone, soil, prediction: label ? { label, confidence: 70 } : null, weather, lastWateredAt: last, now });
      count++;
      assert.ok(d.seconds >= 0 && d.seconds <= 20, 'seconds within 0-20');
      if (!d.water) { assert.equal(d.seconds, 0); continue; }
      waters++;
      assert.equal(soil.ok, true, `watered on a bad sensor: raw ${raw} pct ${p}`);
      assert.ok(raw === null || (raw > 20 && raw < 4090));
      assert.ok(soil.percent < zone.dryBelow + 10, 'only waters when dry-ish');
      if (last) {
        const mins = (now - new Date(last)) / 60000;
        assert.ok(mins >= 10 || mins < 0, `watered during cooldown (${mins} min)`);
      }
      if (weather && weather.rainChanceNext6h >= 60 && weather.rainNext6hMm >= 2) {
        assert.ok(soil.percent < 15, 'only critically dry plants water when rain is coming');
      }
    }
  assert.ok(count > 10000 && waters > 0, `checked ${count} cases, ${waters} waterings`);
});
