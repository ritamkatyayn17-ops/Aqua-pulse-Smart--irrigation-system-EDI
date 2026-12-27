// AquaPulse dashboard: polls /api/status and draws the 3 plant cards.
(() => {
  const $ = id => document.getElementById(id);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const fmt = (v, d = 0) => (v === null || v === undefined || Number.isNaN(Number(v)) ? '--' : Number(v).toFixed(d));
  const pct = v => (v === null || v === undefined ? '--' : `${(v * 100).toFixed(1)}%`);

  const params = new URLSearchParams(location.search);
  let demo = params.has('demo') ? params.get('demo') !== '0' : localStorage.getItem('aquapulse-demo') === '1';
  let state = null, timer = null;

  const STATUS_CHIP = {
    water: ['water', 'Watering'], ok: ['ok', 'OK'], check_sensor: ['check_sensor', 'Check sensor'],
  };
  const SOURCE_LABEL = { sensor: 'DHT11 sensor', weather: 'from weather (DHT11 unreliable)', none: 'no data' };

  function ago(iso) {
    if (!iso) return 'never';
    const s = Math.max(0, Math.round((Date.now() - new Date(iso)) / 1000));
    if (s < 60) return `${s} s ago`;
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return new Date(iso).toLocaleString();
  }

  function chipFor(z) {
    if (z.noData) return ['none', 'No data'];
    if (z.rule === 'R2') return ['wait', 'Cooling down'];
    if (z.rule === 'R4') return ['wait', 'Rain coming'];
    return STATUS_CHIP[z.status] || ['ok', z.status || 'OK'];
  }

  function plantCard(z) {
    const [cls, label] = chipFor(z);
    const soil = z.soil;
    const width = soil === null || soil === undefined ? 0 : Math.max(0, Math.min(100, soil));
    const water = z.water ? `<b>Water ${z.seconds} s</b>` : 'No water';
    const checkHelp = z.status === 'check_sensor'
      ? '<p class="note">Check the AO wire, the GND wire, and that VCC is on 3V3 (not 5V). Dip the probe in water: the raw number must drop.</p>' : '';
    const manualBtn = `<button class="btn primary small" type="button" data-water="${z.id}" ${state?.manualEnabled ? '' : 'disabled'}
        title="${state?.demo ? 'Not available in demo mode' : (state?.manualEnabled ? '' : 'Set WATER_PIN on the server to enable')}">💧 Water now</button>`;
    return `<article class="card" aria-label="${esc(z.name)}">
      <div class="plant-top">
        <div><h3 class="plant-name">${esc(z.name)}</h3><div class="plant-crop">${esc(z.crop)}${z.stage ? ' · ' + esc(z.stage) : ''}</div></div>
        <span class="chip ${cls}">${esc(label)}</span>
      </div>
      <div class="moist"><span class="num">${soil === null || soil === undefined ? '--' : fmt(soil, 0)}</span><span class="unit">% soil moisture</span></div>
      <div class="bar" role="img" aria-label="Soil moisture ${fmt(soil, 0)} percent"><span style="width:${width}%"></span><i style="left:30%" title="Dry level 30%"></i></div>
      <p class="reason">${z.noData ? 'Waiting for the first reading from the ESP32.' : esc(z.reason)}</p>
      ${checkHelp}
      <div class="meta">
        ${z.rule ? `<span>Rule <b>${esc(z.rule)}${z.ruleName ? ' ' + esc(z.ruleName) : ''}</b></span>` : ''}
        ${z.noData ? '' : `<span>Decision <b>${water}</b></span>`}
        ${z.need ? `<span>AI need <b>${esc(z.need)}</b>${z.confidence ? ` (${fmt(z.confidence, 0)}% vote)` : ''}</span>` : ''}
        ${z.raw !== null && z.raw !== undefined ? `<span>Raw <b>${esc(z.raw)}</b></span>` : ''}
      </div>
      <div class="actions">
        ${manualBtn}
        <button class="btn ghost small" type="button" data-chat="${z.id}">💬 Talk to me</button>
      </div>
    </article>`;
  }

  function render(s) {
    state = s;
    window.AquaPulse.state = s;
    $('modeBtn').textContent = s.demo ? 'DEMO MODE' : 'LIVE';
    $('modeBtn').className = `mode ${s.demo ? 'demo' : 'live'}`;
    $('demoBanner').hidden = !s.demo;
    $('updated').textContent = s.demo ? 'Simulated · updated now' : `Last reading ${ago(s.device?.lastSeen)}`;

    const offline = !s.demo && !s.device?.online;
    $('offlineBanner').hidden = !offline;
    if (offline) {
      $('offlineText').textContent = s.device?.lastSeen
        ? `Last reading ${ago(s.device.lastSeen)}. `
        : 'No reading received yet. Tap LIVE at the top to try DEMO MODE. ';
    }
    $('testBanner').hidden = s.demo || !s.device?.testMode || offline;
    const notes = s.air?.notes || [];
    $('airBanner').hidden = !notes.length;
    $('airText').textContent = notes.join('. ') + (notes.length ? '. Using the weather forecast value instead.' : '');
    const errs = [s.storageError && `Storage: ${s.storageError}`, s.weatherError && `Weather: ${s.weatherError}`].filter(Boolean);
    $('errBanner').hidden = !errs.length;
    $('errText').textContent = errs.join(' · ');

    const w = s.weather;
    $('wTemp').textContent = s.air?.temperature != null ? `${fmt(s.air.temperature, 1)}°C` : (w ? `${fmt(w.temperatureC, 1)}°C` : '--');
    $('wTempSrc').textContent = s.air ? SOURCE_LABEL[s.air.tempSource] || '' : 'weather';
    $('wHum').textContent = s.air?.humidity != null ? `${fmt(s.air.humidity, 0)}%` : (w ? `${fmt(w.humidity, 0)}%` : '--');
    $('wHumSrc').textContent = s.air ? SOURCE_LABEL[s.air.humiditySource] || '' : 'weather';
    $('wRainChance').textContent = w ? `${fmt(w.rainChanceNext6h, 0)}%` : '--';
    $('wRainMm').textContent = w ? fmt(w.rainNext6hMm, 1) : '--';
    $('wWind').textContent = w ? fmt(w.windKmh, 0) : '--';

    $('plants').innerHTML = (s.zones || []).map(plantCard).join('');
  }

  async function refresh() {
    try {
      const r = await fetch(`api/status${demo ? '?demo=1' : ''}`, { cache: 'no-store' });
      const s = await r.json();
      if (!s.ok) throw new Error(s.error || `HTTP ${r.status}`);
      render(s);
    } catch (err) {
      $('errBanner').hidden = false;
      $('errText').textContent = navigator.onLine === false
        ? 'You are offline. Showing the last data loaded.'
        : `Could not load data: ${err.message}`;
      $('updated').textContent = 'Connection problem';
    }
  }

  function start() {
    clearInterval(timer);
    refresh();
    timer = setInterval(refresh, demo ? 10000 : 15000);
  }

  $('modeBtn').addEventListener('click', () => {
    demo = !demo;
    localStorage.setItem('aquapulse-demo', demo ? '1' : '0');
    const u = new URL(location.href);
    if (demo) u.searchParams.set('demo', '1'); else u.searchParams.delete('demo');
    history.replaceState(null, '', u);
    start();
  });

  // ---------- Water now ----------
  let waterZone = null;
  $('plants').addEventListener('click', e => {
    const w = e.target.closest('[data-water]');
    if (w && !w.disabled) {
      waterZone = Number(w.dataset.water);
      const z = state.zones.find(x => x.id === waterZone);
      $('waterTitle').textContent = `Water ${z?.name ?? 'plant'} now`;
      $('waterMsg').textContent = '';
      $('waterMsg').className = 'msg';
      $('waterPin').value = '';
      $('waterDlg').showModal();
      return;
    }
    const c = e.target.closest('[data-chat]');
    if (c && window.AquaPulse.openChat) window.AquaPulse.openChat(Number(c.dataset.chat));
  });
  $('waterCancel').addEventListener('click', () => $('waterDlg').close());
  $('waterForm').addEventListener('submit', async e => {
    e.preventDefault();
    $('waterGo').disabled = true;
    try {
      const r = await fetch('api/water', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ zone: waterZone, seconds: Number($('waterSecs').value), pin: $('waterPin').value }) });
      const d = await r.json();
      $('waterMsg').textContent = d.ok ? d.message : d.error;
      $('waterMsg').className = `msg ${d.ok ? 'ok' : 'err'}`;
      if (d.ok) $('waterPin').value = '';
    } catch (err) {
      $('waterMsg').textContent = `Could not send: ${err.message}`;
      $('waterMsg').className = 'msg err';
    } finally {
      $('waterGo').disabled = false;
    }
  });

  // ---------- honest model numbers ----------
  fetch('data/knn_cv.json').then(r => r.json()).then(cv => {
    $('mAcc').textContent = pct(cv.mean.accuracy);
    $('mBal').textContent = pct(cv.mean.balancedAccuracy);
    $('mHighR').textContent = pct(cv.mean.highRecall);
    $('mHighP').textContent = pct(cv.mean.highPrecision);
    $('modelSub').textContent = `Our 7-nearest-neighbour model, tested with ${cv.method}.`;
    $('foldBody').innerHTML = cv.folds.map(f => `<tr><td>${f.fold}</td><td>${pct(f.accuracy)}</td><td>${pct(f.balancedAccuracy)}</td>`
      + `<td>${pct(f.macroF1)}</td><td>${pct(f.highRecall)}</td><td>${pct(f.highPrecision)}</td></tr>`).join('');
  }).catch(() => { $('modelSub').textContent = 'Could not load data/knn_cv.json (run: python3 tools/cross_validate.py).'; });

  // ---------- installable app (PWA) ----------
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => navigator.serviceWorker.register('sw.js').catch(() => {}));
  }
  let installEvent = null;
  window.addEventListener('beforeinstallprompt', e => {
    e.preventDefault();
    installEvent = e;
    if ($('installBtn')) return;
    const b = document.createElement('button');
    b.id = 'installBtn'; b.type = 'button'; b.className = 'mode live'; b.textContent = '⬇ Install app';
    b.addEventListener('click', async () => { installEvent.prompt(); await installEvent.userChoice; b.remove(); });
    $('modeBtn').before(b);
  });
  window.addEventListener('offline', () => { $('errBanner').hidden = false; $('errText').textContent = 'You are offline. Showing the last data loaded.'; });
  window.addEventListener('online', refresh);

  window.AquaPulse = { state: null, isDemo: () => demo, esc };
  start();
})();
