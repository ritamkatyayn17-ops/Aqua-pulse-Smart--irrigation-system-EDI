// One place that turns readings into decisions. Used by the ESP32 endpoint,
// the dashboard's demo mode, and the plant chat's "what if" simulations,
// so all three always agree.

import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { parseRecords, createModel } from './predict.js';
import { getWeather } from './weather.js';
import { checkSoil, checkAir } from './sensors.js';
import { decideZone } from './decide.js';
import { ZONES, LOCATION, SEASONAL_RAINFALL_MM } from './config.js';

let modelPromise;
export function getModel() {
  modelPromise ??= readFile(path.join(process.cwd(), 'irrigation_dataset.csv'), 'utf8')
    .then(text => createModel(parseRecords(text)))
    .catch(err => { modelPromise = undefined; throw err; });
  return modelPromise;
}

// Weather is cached for 10 minutes so the free API isn't called on every request.
let weatherCache = { at: 0, value: null, error: null };
export async function getCachedWeather(fetchWeather = getWeather) {
  if (Date.now() - weatherCache.at < 10 * 60e3 && (weatherCache.value || weatherCache.error)) return weatherCache;
  try {
    weatherCache = { at: Date.now(), value: await fetchWeather(LOCATION.lat, LOCATION.lon), error: null };
  } catch (err) {
    weatherCache = { at: Date.now() - 8 * 60e3, value: null, error: err.message }; // retry in ~2 min
  }
  return weatherCache;
}
export function resetWeatherCacheForTests() { weatherCache = { at: 0, value: null, error: null }; }
export function primeWeatherForTests(value, error = null) { weatherCache = { at: Date.now(), value, error }; }

// input: { soil:[%,%,%], raw:[r,r,r], temperature, humidity }
export async function evaluate(input, { weather = null, lastWaterTimes = {}, now = new Date(), zones = ZONES } = {}) {
  const model = await getModel();
  const air = checkAir(input.temperature, input.humidity, weather);
  const wind = weather?.windKmh ?? 5;
  // Seasonal value, NOT the 6-hour forecast (see docs/DECISIONS.md).
  const rainfall = SEASONAL_RAINFALL_MM ?? model.medianRainfall;
  const soilArr = Array.isArray(input.soil) ? input.soil : [];
  const rawArr = Array.isArray(input.raw) ? input.raw : [];

  const results = zones.map((zone, i) => {
    const soil = checkSoil(rawArr[i], soilArr[i]);
    let prediction = null;
    if (soil.ok && Number.isFinite(air.temperature) && Number.isFinite(air.humidity)) {
      prediction = model.predict({
        Soil_Moisture: soil.percent, Crop_Growth_Stage: zone.stage, Mulching_Used: zone.mulching,
        Wind_Speed_kmh: wind, Temperature_C: air.temperature, Rainfall_mm: rainfall,
        Humidity: air.humidity, Crop_Type: zone.crop,
      });
    }
    const d = decideZone({ zone, soil, prediction, weather, lastWateredAt: lastWaterTimes[zone.id] ?? null, now });
    return { ...d, outOfRange: prediction?.outOfRange ?? [] };
  });

  return {
    used: { temperature: air.temperature, humidity: air.humidity, tempSource: air.tempSource,
      humiditySource: air.humiditySource, windKmh: wind, seasonalRainfallMm: Math.round(rainfall) },
    airNotes: air.notes,
    zones: results,
  };
}
