// Checks every sensor value before anything is decided.
// A bad soil sensor marks ONLY that plant as "check sensor"; the others carry on.

import { SENSOR } from './config.js';

const isNum = v => typeof v === 'number' && Number.isFinite(v);
const toNum = v => (v === null || v === undefined || v === '' ? NaN : Number(v));

// One soil sensor. raw = ADC value 0-4095 (preferred), percent = 0-100.
export function checkSoil(rawIn, percentIn) {
  const raw = toNum(rawIn);
  const percent = toNum(percentIn);
  if (isNum(raw)) {
    if (raw >= SENSOR.rawFaultHigh) {
      return { ok: false, raw, percent: null,
        problem: 'Raw reading stuck at maximum (4095): sensor unplugged, out of soil, or getting more than 3.3V' };
    }
    if (raw <= SENSOR.rawFaultLow) {
      return { ok: false, raw, percent: null, problem: 'Raw reading near 0: possible short circuit in the sensor wiring' };
    }
  }
  if (!isNum(percent) || percent < 0 || percent > 100) {
    return { ok: false, raw: isNum(raw) ? raw : null, percent: null, problem: 'Moisture value missing or invalid' };
  }
  return { ok: true, raw: isNum(raw) ? raw : null, percent: Math.round(percent * 10) / 10, problem: null };
}

// DHT11 values; falls back to the weather forecast when the sensor looks wrong.
export function checkAir(tempIn, humidityIn, weather) {
  const t = toNum(tempIn), h = toNum(humidityIn);
  const notes = [];
  let temperature = t, humidity = h, tempSource = 'sensor', humiditySource = 'sensor';

  if (!isNum(t) || t < SENSOR.tempMin || t > SENSOR.tempMax) {
    notes.push(isNum(t) ? `DHT11 temperature ${t}°C is outside 0-50°C` : 'DHT11 temperature missing');
    temperature = weather?.temperatureC ?? NaN; tempSource = 'weather';
  }
  if (!isNum(h) || h < SENSOR.humidityMin || h > SENSOR.humidityMax) {
    notes.push(isNum(h) ? `DHT11 humidity ${h}% is outside its reliable 20-90% range` : 'DHT11 humidity missing');
    humidity = weather?.humidity ?? NaN; humiditySource = 'weather';
  }
  if (!isNum(temperature)) tempSource = 'none';
  if (!isNum(humidity)) humiditySource = 'none';
  return { temperature, humidity, tempSource, humiditySource, notes, sensorTemp: isNum(t) ? t : null,
    sensorHumidity: isNum(h) ? h : null };
}
