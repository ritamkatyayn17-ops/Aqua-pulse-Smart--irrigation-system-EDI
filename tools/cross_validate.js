// Honest test of OUR model (7-nearest-neighbours in server/predict.js) with
// stratified 5-fold cross-validation. The 99.8% in evaluation_metrics.csv came
// from a different model; this measures the one the website actually uses.
//
//   npm run cv      -> prints results and writes data/knn_cv.json
//
// Each fold: the model is built ONLY from the other 4 folds (ranges included),
// then predicts the held-out fold. Fixed random seed, so results are repeatable.

import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { parseRecords, createModel } from '../server/predict.js';

const LABELS = ['Low', 'Medium', 'High'];
const FOLDS = 5;
const SEED = 42;

function rng(seed) { // mulberry32
  let a = seed >>> 0;
  return () => { a |= 0; a = (a + 0x6D2B79F5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

const records = parseRecords(readFileSync(new URL('../irrigation_dataset.csv', import.meta.url), 'utf8'));
const rand = rng(SEED);
const foldOf = new Array(records.length);
for (const label of LABELS) {            // stratified: each fold gets the same class mix
  const idx = records.map((r, i) => (r.Irrigation_Need === label ? i : -1)).filter(i => i >= 0);
  for (let i = idx.length - 1; i > 0; i--) { const j = Math.floor(rand() * (i + 1)); [idx[i], idx[j]] = [idx[j], idx[i]]; }
  idx.forEach((recIndex, k) => { foldOf[recIndex] = k % FOLDS; });
}

function metrics(pairs) {
  const m = {};
  for (const L of LABELS) {
    const tp = pairs.filter(p => p.actual === L && p.pred === L).length;
    const fn = pairs.filter(p => p.actual === L && p.pred !== L).length;
    const fp = pairs.filter(p => p.actual !== L && p.pred === L).length;
    const recall = tp + fn ? tp / (tp + fn) : 0;
    const precision = tp + fp ? tp / (tp + fp) : 0;
    m[L] = { recall, precision, f1: recall + precision ? 2 * recall * precision / (recall + precision) : 0, support: tp + fn };
  }
  const accuracy = pairs.filter(p => p.actual === p.pred).length / pairs.length;
  return {
    accuracy,
    balancedAccuracy: LABELS.reduce((s, L) => s + m[L].recall, 0) / LABELS.length,
    macroF1: LABELS.reduce((s, L) => s + m[L].f1, 0) / LABELS.length,
    highRecall: m.High.recall, highPrecision: m.High.precision,
    perClass: m,
  };
}

const started = Date.now();
const folds = [];
const all = [];
for (let f = 0; f < FOLDS; f++) {
  const train = records.filter((_, i) => foldOf[i] !== f);
  const test = records.filter((_, i) => foldOf[i] === f);
  const model = createModel(train);
  const pairs = test.map(r => ({ actual: r.Irrigation_Need, pred: model.predict(r).label }));
  all.push(...pairs);
  const m = metrics(pairs);
  folds.push({ fold: f + 1, n: test.length, ...m });
  console.log(`Fold ${f + 1}: accuracy ${(m.accuracy * 100).toFixed(1)}%  balanced ${(m.balancedAccuracy * 100).toFixed(1)}%  `
    + `macro F1 ${(m.macroF1 * 100).toFixed(1)}%  High recall ${(m.highRecall * 100).toFixed(1)}%  High precision ${(m.highPrecision * 100).toFixed(1)}%`);
}

const mean = k => folds.reduce((s, f) => s + f[k], 0) / FOLDS;
const confusion = LABELS.map(a => LABELS.map(p => all.filter(x => x.actual === a && x.pred === p).length));
const out = {
  model: '7-nearest-neighbours (server/predict.js)',
  method: `Stratified ${FOLDS}-fold cross-validation, seed ${SEED}, ${records.length} rows`,
  generatedAt: new Date().toISOString(),
  mean: { accuracy: mean('accuracy'), balancedAccuracy: mean('balancedAccuracy'), macroF1: mean('macroF1'),
    highRecall: mean('highRecall'), highPrecision: mean('highPrecision') },
  classCounts: Object.fromEntries(LABELS.map(L => [L, records.filter(r => r.Irrigation_Need === L).length])),
  confusion: { labels: LABELS, rows: 'actual', cols: 'predicted', matrix: confusion },
  folds: folds.map(f => ({ fold: f.fold, n: f.n, accuracy: f.accuracy, balancedAccuracy: f.balancedAccuracy,
    macroF1: f.macroF1, highRecall: f.highRecall, highPrecision: f.highPrecision })),
};
mkdirSync(new URL('../data/', import.meta.url), { recursive: true });
writeFileSync(new URL('../data/knn_cv.json', import.meta.url), JSON.stringify(out, null, 2) + '\n');
console.log(`\nMEAN  accuracy ${(out.mean.accuracy * 100).toFixed(1)}%  balanced ${(out.mean.balancedAccuracy * 100).toFixed(1)}%  `
  + `macro F1 ${(out.mean.macroF1 * 100).toFixed(1)}%  High recall ${(out.mean.highRecall * 100).toFixed(1)}%  `
  + `High precision ${(out.mean.highPrecision * 100).toFixed(1)}%`);
console.log('Confusion (rows = actual Low/Medium/High, cols = predicted):', JSON.stringify(confusion));
console.log(`Saved data/knn_cv.json (${((Date.now() - started) / 1000).toFixed(1)} s)`);
