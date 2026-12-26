// POST /api/chat  { "zone": 1, "message": "How are you?", "lang": "en"|"hi"|"mr", "demo": false }
// The plant answers as "I" from its real (or demo) readings. A proof card made
// by OUR code is returned with every answer. "What if" questions are simulated
// with the real model + rules. The chat has no way to water or change settings.

import { getCachedWeather } from '../server/engine.js';
import { getStore } from '../server/storage.js';
import { liveStatus, demoStatus } from './status.js';
import { ZONES, CHAT } from '../server/config.js';
import { getBody, visitorKey, methodNotAllowed, noStore } from '../server/http.js';
import {
  LANGS, looksLikeWhatIf, EXTRACT_SCHEMA, EXTRACT_SYSTEM, validateWhatIf, regexExtract, simulate, proofCard,
  fallbackReply, answerSystemPrompt, buildAnswerInput, askGemini, GeminiUnavailable,
} from '../server/plantchat.js';

export default async function handler(req, res, deps = {}) {
  noStore(res);
  if (req.method !== 'POST') return methodNotAllowed(res, 'POST');
  const ask = deps.askGemini ?? askGemini;

  const body = getBody(req) || {};
  const zoneCfg = ZONES.find(z => z.id === Number(body.zone));
  const lang = LANGS[body.lang] ? body.lang : 'en';
  const message = typeof body.message === 'string' ? body.message.trim() : '';
  if (!zoneCfg) return res.status(400).json({ ok: false, error: 'zone must be 1, 2 or 3' });
  if (!message) return res.status(400).json({ ok: false, error: 'Message is empty' });
  if (message.length > CHAT.maxMessageChars) {
    return res.status(400).json({ ok: false, error: `Message too long (max ${CHAT.maxMessageChars} characters)` });
  }

  // Rate limits per visitor.
  const store = getStore();
  const key = visitorKey(req);
  try {
    const minute = await store.countAttempts('chat', key, new Date(Date.now() - 60e3).toISOString());
    const day = await store.countAttempts('chat', key, new Date(Date.now() - 86400e3).toISOString());
    if (minute >= CHAT.perMinute || day >= CHAT.perDay) {
      return res.status(429).json({ ok: false, error: 'Too many messages. Please wait a minute.' });
    }
    await store.addAttempt('chat', key, true);
  } catch { /* if storage is down, still answer */ }

  // Facts come from our own code.
  const { value: weather } = await getCachedWeather();
  const demo = !!body.demo;
  const status = demo ? await demoStatus(weather) : await liveStatus(weather);
  const zone = status.zones.find(z => z.id === zoneCfg.id);
  const kind = demo ? 'demo' : (zone?.noData ? 'no_data' : 'live');
  const current = { soil: zone?.soil ?? null, temperature: status.air?.temperature ?? null, humidity: status.air?.humidity ?? null };

  // "What if": extract -> validate -> simulate.
  let what = { isWhatIf: false, values: {}, rejected: [] };
  let extractedBy = null;
  if (looksLikeWhatIf(message)) {
    try {
      what = validateWhatIf(await ask({ system: EXTRACT_SYSTEM, input: message, schema: EXTRACT_SCHEMA, maxTokens: 120 }));
      extractedBy = 'gemini';
    } catch {
      what = validateWhatIf(regexExtract(message));
      extractedBy = 'regex';
    }
  }

  let simulation = null;
  if (what.isWhatIf && Object.keys(what.values).length) {
    simulation = await simulate(zoneCfg, current, weather, what.values);
  }

  const shownZone = simulation ? simulation.zone : zone;
  const proof = proofCard({
    kind: simulation ? 'simulation' : kind,
    zone: shownZone,
    temperature: simulation ? simulation.input.temperature : status.air?.temperature ?? weather?.temperatureC,
    rainChance: simulation ? simulation.weather.rainChanceNext6h : weather?.rainChanceNext6h,
    time: simulation ? new Date().toISOString() : zone?.decidedAt ?? status.device?.lastSeen,
  });

  const facts = {
    kind: proof.kind,
    plant: { name: zoneCfg.name, crop: zoneCfg.crop, growthStage: zoneCfg.stage },
    soilMoisturePercent: proof.soil,
    airTemperatureC: proof.temperature,
    rainChanceNext6hPercent: proof.rainChance,
    decision: proof.decision,
    ruleUsed: proof.rule,
    reason: proof.reason,
    aiNeed: shownZone?.need ?? null,
    sensorStatus: shownZone?.status === 'check_sensor' ? 'faulty - needs checking' : (shownZone?.noData ? 'no reading yet' : 'ok'),
    deviceOnline: demo ? true : !!status.device?.online,
    simulatedValues: simulation ? what.values : undefined,
    ignoredImpossibleValues: what.rejected.length ? what.rejected : undefined,
  };

  let reply, source = 'gemini', note = null;
  try {
    reply = await ask({ system: answerSystemPrompt({ lang, zoneCfg }), input: buildAnswerInput({ facts, message }), maxTokens: 300 });
    reply = String(reply).slice(0, 1200);
  } catch (err) {
    source = 'fallback';
    note = err instanceof GeminiUnavailable ? err.message : 'AI error';
    reply = fallbackReply({ lang, zoneCfg, zone: shownZone, simulation: !!simulation, rejected: what.rejected, message });
  }

  return res.status(200).json({ ok: true, reply, source, note, lang, simulation: !!simulation, extractedBy,
    simulatedValues: simulation ? what.values : null, rejected: what.rejected, proof, demo });
}
