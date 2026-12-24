// AquaPulse service worker: makes the dashboard installable and gives a clear
// offline message. Live data (api/) is NEVER cached, so old readings can't be
// mistaken for current ones.
const VERSION = 'aquapulse-v1';
const SHELL = [
  './', 'index.html', 'styles.css', 'app.js', 'chat.js', 'offline.html', 'manifest.webmanifest',
  'icons/icon.svg', 'icons/icon-192.png', 'icons/icon-512.png', 'data/knn_cv.json',
];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== VERSION).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin) return;

  if (url.pathname.includes('/api/')) {
    // Live data: network only. When offline, answer with a clear JSON error.
    e.respondWith(fetch(e.request).catch(() => new Response(
      JSON.stringify({ ok: false, offline: true, error: 'You are offline. Live readings need the internet.' }),
      { status: 503, headers: { 'Content-Type': 'application/json' } })));
    return;
  }

  if (e.request.mode === 'navigate') {
    // Pages: try the network first (fresh code), fall back to cache, then offline page.
    e.respondWith(fetch(e.request)
      .then(r => { const copy = r.clone(); caches.open(VERSION).then(c => c.put(e.request, copy)); return r; })
      .catch(async () => (await caches.match(e.request)) || (await caches.match('index.html')) || caches.match('offline.html')));
    return;
  }

  // Static files: cache first, update in the background.
  e.respondWith(caches.match(e.request).then(hit => {
    const net = fetch(e.request).then(r => {
      if (r.ok) { const copy = r.clone(); caches.open(VERSION).then(c => c.put(e.request, copy)); }
      return r;
    }).catch(() => hit);
    return hit || net;
  }));
});
