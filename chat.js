// "Talk to your plant" chat window. One conversation per plant.
// Proof cards come from the server's own code, not from Gemini.
(() => {
  const $ = id => document.getElementById(id);
  const AP = window.AquaPulse;
  const esc = AP.esc;
  const dlg = $('chatDlg'), log = $('chatLog'), input = $('chatInput'), langSel = $('chatLang');
  const histories = { 1: [], 2: [], 3: [] };
  let zone = 1, busy = false;

  const VOICE_LANG = { en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN' };
  const UI = {
    en: { ph: 'Type a message…', hello: n => `Hi! I'm ${n}. Ask me how I'm doing, or "what if the soil was 10%?"`,
      live: 'LIVE READING', demo: 'DEMO DATA', simulation: 'SIMULATION', no_data: 'NO READING YET',
      soil: 'Soil', temp: 'Temperature', rain: 'Rain chance (6 h)', decision: 'Decision', rule: 'Rule', time: 'Time',
      simTag: 'SIMULATION, not real readings', fallbackTag: 'SIMPLE ANSWER (AI unavailable)', err: 'Sorry, something went wrong:' },
    hi: { ph: 'संदेश लिखें…', hello: n => `नमस्ते! मैं ${n} हूँ। पूछिए मैं कैसा हूँ, या "अगर मिट्टी 10% हो तो?"`,
      live: 'असली रीडिंग', demo: 'डेमो डेटा', simulation: 'सिमुलेशन', no_data: 'अभी कोई रीडिंग नहीं',
      soil: 'मिट्टी', temp: 'तापमान', rain: 'बारिश की संभावना (6 घंटे)', decision: 'फ़ैसला', rule: 'नियम', time: 'समय',
      simTag: 'सिमुलेशन, असली रीडिंग नहीं', fallbackTag: 'सरल जवाब (AI उपलब्ध नहीं)', err: 'माफ़ कीजिए, कुछ गड़बड़ हुई:' },
    mr: { ph: 'संदेश लिहा…', hello: n => `नमस्कार! मी ${n} आहे. मला विचारा मी कसा आहे, किंवा "जर माती 10% असेल तर?"`,
      live: 'खरी रीडिंग', demo: 'डेमो डेटा', simulation: 'सिम्युलेशन', no_data: 'अजून रीडिंग नाही',
      soil: 'माती', temp: 'तापमान', rain: 'पावसाची शक्यता (6 तास)', decision: 'निर्णय', rule: 'नियम', time: 'वेळ',
      simTag: 'सिम्युलेशन, खरी रीडिंग नाही', fallbackTag: 'साधे उत्तर (AI उपलब्ध नाही)', err: 'माफ करा, काहीतरी चुकले:' },
  };
  const ui = () => UI[langSel.value] || UI.en;

  langSel.value = localStorage.getItem('aquapulse-lang') || 'en';
  langSel.addEventListener('change', () => {
    localStorage.setItem('aquapulse-lang', langSel.value);
    input.placeholder = ui().ph;
    if (recog) recog.lang = VOICE_LANG[langSel.value];
  });

  // ---------- read answers aloud (if the browser can) ----------
  const canSpeak = 'speechSynthesis' in window;
  let speakOn = localStorage.getItem('aquapulse-speak') === '1';
  if (canSpeak) {
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'btn ghost small'; b.id = 'speakBtn';
    const paint = () => { b.textContent = speakOn ? '🔊' : '🔈'; b.title = speakOn ? 'Reading answers aloud' : 'Read answers aloud'; b.setAttribute('aria-pressed', speakOn); };
    paint();
    b.addEventListener('click', () => { speakOn = !speakOn; localStorage.setItem('aquapulse-speak', speakOn ? '1' : '0'); paint(); if (!speakOn) speechSynthesis.cancel(); });
    $('chatClose').before(b);
  }
  function speak(text) {
    if (!canSpeak || !speakOn) return;
    const u = new SpeechSynthesisUtterance(text);
    u.lang = VOICE_LANG[langSel.value];
    const voice = speechSynthesis.getVoices().find(v => v.lang?.toLowerCase().startsWith(u.lang.toLowerCase().slice(0, 2)));
    if (voice) u.voice = voice;
    speechSynthesis.cancel();
    speechSynthesis.speak(u);
  }

  // ---------- speak to type (if the browser can) ----------
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recog = null;
  if (SR) {
    recog = new SR();
    recog.lang = VOICE_LANG[langSel.value];
    recog.interimResults = false;
    recog.maxAlternatives = 1;
    const mic = $('micBtn');
    mic.hidden = false;
    recog.onresult = e => { input.value = (input.value + ' ' + e.results[0][0].transcript).trim().slice(0, 300); input.focus(); };
    recog.onend = () => mic.classList.remove('rec');
    recog.onerror = () => mic.classList.remove('rec');
    mic.addEventListener('click', () => {
      if (mic.classList.contains('rec')) { recog.stop(); return; }
      try { recog.lang = VOICE_LANG[langSel.value]; recog.start(); mic.classList.add('rec'); } catch { /* already running */ }
    });
  }

  // ---------- rendering ----------
  function proofHtml(p) {
    if (!p) return '';
    const u = ui();
    const row = (k, v) => `<div><span>${esc(k)}</span><span>${esc(v ?? '--')}</span></div>`;
    return `<div class="proof ${p.kind === 'simulation' ? 'sim' : ''}"><b>✔ ${esc(u[p.kind] || p.kind)}</b>`
      + row(u.soil, p.soil === null ? '--' : `${Math.round(p.soil)}%`)
      + row(u.temp, p.temperature === null ? '--' : `${p.temperature}°C`)
      + row(u.rain, p.rainChance === null ? '--' : `${p.rainChance}%`)
      + row(u.decision, p.decision)
      + row(u.rule, p.rule)
      + row(u.time, p.time ? new Date(p.time).toLocaleTimeString() : '--')
      + '</div>';
  }
  function bubble(h) {
    const el = document.createElement('div');
    el.className = `bubble ${h.who}`;
    if (h.who === 'me') el.textContent = h.text;
    else {
      const tags = (h.simulation ? `<span class="tag sim">${esc(ui().simTag)}</span><br>` : '')
        + (h.source === 'fallback' ? `<span class="tag fallback">${esc(ui().fallbackTag)}</span><br>` : '');
      el.innerHTML = tags + esc(h.text) + proofHtml(h.proof);
    }
    return el;
  }
  function draw() {
    log.innerHTML = '';
    const z = AP.state?.zones?.find(x => x.id === zone);
    log.append(bubble({ who: 'plant', text: ui().hello(z?.name ?? `Plant ${zone}`) }));
    for (const h of histories[zone]) log.append(bubble(h));
    log.scrollTop = log.scrollHeight;
  }

  AP.openChat = id => {
    zone = id;
    const z = AP.state?.zones?.find(x => x.id === zone);
    $('chatTitle').textContent = `💬 ${z?.name ?? 'Plant'}${AP.isDemo() ? ' (demo)' : ''}`;
    input.placeholder = ui().ph;
    draw();
    dlg.showModal();
    setTimeout(() => input.focus(), 50);
  };
  $('chatClose').addEventListener('click', () => { if (canSpeak) speechSynthesis.cancel(); dlg.close(); });

  input.addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('chatForm').requestSubmit(); } });
  $('chatForm').addEventListener('submit', async e => {
    e.preventDefault();
    const text = input.value.trim().slice(0, 300);
    if (!text || busy) return;
    busy = true;
    input.value = '';
    histories[zone].push({ who: 'me', text });
    draw();
    const wait = bubble({ who: 'plant', text: '…' });
    log.append(wait);
    try {
      const r = await fetch('api/chat', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ zone, message: text, lang: langSel.value, demo: AP.isDemo() }) });
      const d = await r.json();
      if (!d.ok) throw new Error(d.error || `HTTP ${r.status}`);
      histories[zone].push({ who: 'plant', text: d.reply, proof: d.proof, simulation: d.simulation, source: d.source });
      speak(d.reply);
    } catch (err) {
      histories[zone].push({ who: 'plant', text: `${ui().err} ${err.message}` });
    } finally {
      busy = false;
      draw();
    }
  });
})();
