// POST /api/water  { "zone": 1, "seconds": 10, "pin": "1234" }
// "Water now" from the dashboard. The PIN is checked HERE on the server
// (WATER_PIN env var), with limited attempts per visitor. A correct request
// only queues a command; the ESP32 picks it up at its next check and still
// applies its own limits (20 s cap, 60 s apart, daily max).

import { getStore } from '../server/storage.js';
import { MANUAL } from '../server/config.js';
import { getBody, visitorKey, safeEqual, methodNotAllowed, noStore } from '../server/http.js';

export default async function handler(req, res) {
  noStore(res);
  if (req.method !== 'POST') return methodNotAllowed(res, 'POST');
  const pinSetting = process.env.WATER_PIN;
  if (!pinSetting) return res.status(503).json({ ok: false, error: '"Water now" is not set up (WATER_PIN missing on the server)' });

  const body = getBody(req) || {};
  const zone = Number(body.zone);
  const seconds = body.seconds === undefined ? MANUAL.defaultSeconds : Math.round(Number(body.seconds));
  if (![1, 2, 3].includes(zone)) return res.status(400).json({ ok: false, error: 'zone must be 1, 2 or 3' });
  if (!Number.isFinite(seconds) || seconds < 1 || seconds > MANUAL.maxSeconds) {
    return res.status(400).json({ ok: false, error: `seconds must be 1-${MANUAL.maxSeconds}` });
  }

  const store = getStore();
  const key = visitorKey(req);
  try {
    const since = new Date(Date.now() - MANUAL.pinWindowMinutes * 60e3).toISOString();
    const fails = await store.countAttempts('pin', key, since, false);
    if (fails >= MANUAL.pinMaxFails) {
      return res.status(429).json({ ok: false, error: `Too many wrong PINs. Try again in ${MANUAL.pinWindowMinutes} minutes.` });
    }
    if (!safeEqual(String(body.pin ?? ''), pinSetting)) {
      await store.addAttempt('pin', key, false);
      const left = MANUAL.pinMaxFails - fails - 1;
      return res.status(401).json({ ok: false, error: `Wrong PIN (${left} ${left === 1 ? 'try' : 'tries'} left)` });
    }
    const hour = new Date(Date.now() - 3600e3).toISOString();
    if (await store.countAttempts('pin', key, hour, true) >= 10) {
      return res.status(429).json({ ok: false, error: 'Too many "Water now" requests this hour' });
    }
    await store.addAttempt('pin', key, true);
    const expiresAt = new Date(Date.now() + MANUAL.commandExpiryMinutes * 60e3).toISOString();
    await store.addCommand({ zone, seconds, expiresAt });
    return res.status(200).json({ ok: true,
      message: `Queued: plant ${zone} for ${seconds} s. The ESP32 waters it at its next check (about 1 minute), if its own safety limits allow.` });
  } catch (err) {
    return res.status(500).json({ ok: false, error: `Storage problem: ${err.message}` });
  }
}
