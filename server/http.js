// Small helpers shared by the api/ endpoints.

import { createHash, timingSafeEqual } from 'node:crypto';

export function getBody(req) {
  if (req.body && typeof req.body === 'object') return req.body;
  if (typeof req.body === 'string') { try { return JSON.parse(req.body); } catch { return null; } }
  return {};
}

// Visitors are identified only by a salted hash of their IP (never stored raw).
export function visitorKey(req) {
  const fwd = String(req.headers?.['x-forwarded-for'] || '').split(',')[0].trim();
  const ip = fwd || req.socket?.remoteAddress || 'unknown';
  return createHash('sha256').update((process.env.IP_HASH_SALT || 'aquapulse') + ip).digest('hex').slice(0, 32);
}

export function safeEqual(a, b) {
  const x = Buffer.from(String(a ?? '')), y = Buffer.from(String(b ?? ''));
  return x.length === y.length && timingSafeEqual(x, y);
}

export function methodNotAllowed(res, allow) {
  res.setHeader('Allow', allow);
  return res.status(405).json({ ok: false, error: `Use ${allow}` });
}

export function noStore(res) { res.setHeader('Cache-Control', 'no-store'); }
