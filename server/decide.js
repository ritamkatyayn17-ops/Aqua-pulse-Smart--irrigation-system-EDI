// The watering decision for one plant. Rules are checked in order and the
// first one that matches wins. Each answer says which rule was used, so the
// dashboard and the plant chat can show exactly why.
//
//   R1 Check sensor   - bad soil reading           -> never water
//   R2 Cooling down   - watered < 10 min ago       -> wait
//   R3 Critically dry - soil < 15%                 -> water 20 s (even if rain)
//   R4 Rain coming    - rain likely in next 6 h    -> skip
//   R5 Dry            - soil below plant's level   -> water (AI need sets time)
//   R6 Top-up         - nearly dry and AI says High-> short watering
//   R7 Moist enough   - otherwise                  -> no water

import { RULES } from './config.js';

export const RULE_NAMES = {
  R1: 'Check sensor', R2: 'Cooling down', R3: 'Critically dry', R4: 'Rain coming',
  R5: 'Soil dry', R6: 'Top-up', R7: 'Moist enough', R0: 'No AI prediction',
};

// zone: settings; soil: result of checkSoil(); prediction: {label, confidence} or null;
// weather: forecast or null; lastWateredAt: Date/ISO string or null; now: Date
export function decideZone({ zone, soil, prediction, weather, lastWateredAt = null, now = new Date() }) {
  const base = { id: zone.id, name: zone.name, crop: zone.crop, soil: soil.percent, raw: soil.raw,
    need: prediction?.label ?? null, confidence: prediction?.confidence ?? null };
  const result = (rule, water, seconds, reason, extra = {}) => ({
    ...base, status: rule === 'R1' ? 'check_sensor' : (water ? 'water' : 'ok'),
    rule, ruleName: RULE_NAMES[rule], water, seconds: water ? Math.min(Math.round(seconds), RULES.maxSeconds) : 0,
    reason, ...extra,
  });

  if (!soil.ok) return result('R1', false, 0, `Check sensor: ${soil.problem}`);

  const s = soil.percent;
  if (lastWateredAt) {
    const minutes = (now - new Date(lastWateredAt)) / 60000;
    if (minutes >= 0 && minutes < RULES.cooldownMinutes) {
      const wait = Math.ceil(RULES.cooldownMinutes - minutes);
      return result('R2', false, 0, `Watered ${Math.floor(minutes)} min ago - waiting ${wait} more min for water to soak in`);
    }
  }

  if (s < RULES.criticalBelow) {
    return result('R3', true, RULES.seconds.High, `Soil critically dry (${s}%)`);
  }

  const rainComing = !!weather && weather.rainChanceNext6h >= RULES.rainSkipChance
    && weather.rainNext6hMm >= RULES.rainSkipMm;
  if (rainComing && s < zone.dryBelow + 10) {
    return result('R4', false, 0,
      `Rain expected (${weather.rainChanceNext6h}% chance, ${weather.rainNext6hMm} mm in 6 h) - letting the rain do it`);
  }

  const need = prediction?.label;
  if (s < zone.dryBelow) {
    const secs = RULES.seconds[need] ?? RULES.seconds.Medium;
    return result('R5', true, secs, `Soil dry (${s}% < ${zone.dryBelow}%), AI need ${need ?? 'unknown'}`);
  }
  if (need === 'High' && s < zone.dryBelow + 10) {
    return result('R6', true, RULES.seconds.High / 2, `Nearly dry (${s}%) and AI need High - short top-up`);
  }
  return result('R7', false, 0, `Moist enough (${s}%), AI need ${need ?? 'unknown'}`);
}
