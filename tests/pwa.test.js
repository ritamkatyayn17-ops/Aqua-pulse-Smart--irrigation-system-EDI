import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';

test('manifest is valid and every icon exists', () => {
  const m = JSON.parse(readFileSync('manifest.webmanifest', 'utf8'));
  assert.equal(m.display, 'standalone');
  assert.ok(m.icons.some(i => i.sizes === '192x192'));
  assert.ok(m.icons.some(i => i.sizes === '512x512' && i.purpose === 'maskable'));
  for (const i of m.icons) assert.ok(existsSync(i.src), `${i.src} missing`);
});

test('service worker caches the app shell but never live data', () => {
  const sw = readFileSync('sw.js', 'utf8');
  const shell = sw.match(/const SHELL = \[([\s\S]*?)\];/)[1];
  assert.ok(!shell.includes('api/'), 'api responses must not be pre-cached');
  for (const f of shell.match(/'([^']+)'/g).map(s => s.slice(1, -1)).filter(f => f !== './')) {
    assert.ok(existsSync(f), `${f} listed in SHELL but missing`);
  }
  assert.match(sw, /url\.pathname\.includes\('\/api\/'\)[\s\S]*?offline: true/);
});

test('index links the manifest and registers the service worker', () => {
  assert.match(readFileSync('index.html', 'utf8'), /rel="manifest" href="manifest.webmanifest"/);
  assert.match(readFileSync('app.js', 'utf8'), /serviceWorker\.register\('sw.js'\)/);
});
