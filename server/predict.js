// AquaPulse AI model: k-nearest neighbours over irrigation_dataset.csv.
// Same method as the planner on index.html: find the 7 most similar rows
// in the dataset and let them vote on Low / Medium / High irrigation need.

export const FEATURES = [
  'Soil_Moisture', 'Crop_Growth_Stage', 'Mulching_Used', 'Wind_Speed_kmh',
  'Temperature_C', 'Rainfall_mm', 'Humidity', 'Crop_Type',
];
export const NUMERIC = new Set(['Soil_Moisture', 'Wind_Speed_kmh', 'Temperature_C', 'Rainfall_mm', 'Humidity']);
export const CROPS = ['Wheat', 'Maize', 'Rice', 'Cotton', 'Potato', 'Sugarcane'];
export const STAGES = ['Sowing', 'Vegetative', 'Flowering', 'Harvest'];

const K = 7;

// Small CSV reader (handles quoted cells).
export function parseCsv(text) {
  const rows = [];
  let row = [], cell = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '"') {
      if (quoted && text[i + 1] === '"') { cell += '"'; i++; } else quoted = !quoted;
    } else if (c === ',' && !quoted) {
      row.push(cell); cell = '';
    } else if ((c === '\n' || c === '\r') && !quoted) {
      if (c === '\r' && text[i + 1] === '\n') i++;
      row.push(cell);
      if (row.some(v => v.trim())) rows.push(row);
      row = []; cell = '';
    } else cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

export function parseRecords(text) {
  const rows = parseCsv(text.replace(/^﻿/, ''));
  const head = rows.shift().map(v => v.trim());
  const ix = Object.fromEntries(head.map((v, i) => [v, i]));
  for (const k of [...FEATURES, 'Irrigation_Need']) {
    if (ix[k] === undefined) throw new Error(`Dataset is missing column ${k}`);
  }
  return rows
    .map(r => Object.fromEntries([...FEATURES, 'Irrigation_Need'].map(k =>
      [k, NUMERIC.has(k) ? Number(r[ix[k]]) : String(r[ix[k]] ?? '').trim()])))
    .filter(r => FEATURES.every(k => !NUMERIC.has(k) || Number.isFinite(r[k])) && r.Irrigation_Need);
}

function median(values) {
  const s = [...values].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

// Builds the model once; returns predict() plus facts about the data.
export function createModel(records) {
  const ranges = {}, min = {}, max = {};
  for (const key of NUMERIC) {
    const values = records.map(r => r[key]);
    min[key] = Math.min(...values);
    max[key] = Math.max(...values);
    ranges[key] = (max[key] - min[key]) || 1;
  }
  const medianRainfall = median(records.map(r => r.Rainfall_mm));

  const numericKeys = [...NUMERIC];
  const textKeys = FEATURES.filter(k => !NUMERIC.has(k));

  function predict(input) {
    // Keep only the K closest rows (sorted), instead of sorting all 8000.
    const nearest = [];
    for (const r of records) {
      let d = 0;
      for (const key of numericKeys) d += Math.abs(input[key] - r[key]) / ranges[key];
      for (const key of textKeys) if (input[key] !== r[key]) d += 1;
      if (nearest.length < K || d < nearest[nearest.length - 1].d) {
        let i = nearest.length < K ? nearest.length : K - 1;
        nearest[i] = { label: r.Irrigation_Need, d };
        while (i > 0 && nearest[i - 1].d > nearest[i].d) {
          [nearest[i - 1], nearest[i]] = [nearest[i], nearest[i - 1]];
          i--;
        }
      }
    }
    const votes = {};
    for (const n of nearest) votes[n.label] = (votes[n.label] || 0) + 1 / (n.d + 0.05);
    const label = Object.keys(votes).sort((a, b) => votes[b] - votes[a])[0];
    const total = Object.values(votes).reduce((a, b) => a + b, 0);

    // Values outside what the dataset covers make the estimate less reliable.
    const outOfRange = [...NUMERIC].filter(k => input[k] < min[k] || input[k] > max[k]);
    return { label, confidence: Math.round(1000 * votes[label] / total) / 10, outOfRange };
  }

  return { predict, size: records.length, min, max, medianRainfall };
}
