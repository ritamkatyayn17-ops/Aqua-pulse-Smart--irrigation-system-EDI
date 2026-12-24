// Where readings, decisions, watering commands and rate-limit attempts are kept.
//   - Supabase  (when SUPABASE_URL + SUPABASE_SECRET_KEY are set)  <- use this online
//   - File      (.data/store.json, laptop only, when Supabase isn't set)
//   - Memory    (Vercel without Supabase: works, but forgets on every cold start)
// The secret key is only ever used here, on the server.

import { readFile, writeFile, mkdir } from 'node:fs/promises';
import path from 'node:path';

const KEEP = { readings: 300, decisions: 900, waterings: 300, commands: 100, attempts: 500 };

// ---------- shared logic (works on plain arrays) ----------
function newest(rows) { return rows.reduce((a, b) => (!a || b.created_at > a.created_at ? b : a), null); }

function lastWaterTimes(decisions, waterings) {
  const out = {};
  for (const row of [...decisions.filter(d => d.water), ...waterings]) {
    if (!out[row.zone] || row.created_at > out[row.zone]) out[row.zone] = row.created_at;
  }
  return out;
}

// ---------- in-memory / file store ----------
class LocalStore {
  constructor(file = null) {
    this.kind = file ? 'file' : 'memory';
    this.file = file;
    this.data = null;
    this.nextId = 1;
  }
  async load() {
    if (this.data) return this.data;
    this.data = { readings: [], decisions: [], waterings: [], commands: [], attempts: [] };
    if (this.file) {
      try { Object.assign(this.data, JSON.parse(await readFile(this.file, 'utf8'))); } catch { /* new file */ }
      const ids = Object.values(this.data).flat().map(r => r.id || 0);
      this.nextId = Math.max(0, ...ids) + 1;
    }
    return this.data;
  }
  async save() {
    for (const [t, max] of Object.entries(KEEP)) this.data[t] = this.data[t].slice(-max);
    if (!this.file) return;
    await mkdir(path.dirname(this.file), { recursive: true });
    await writeFile(this.file, JSON.stringify(this.data));
  }
  async insert(table, rows) {
    const d = await this.load();
    const stamped = rows.map(r => ({ id: this.nextId++, created_at: new Date().toISOString(), ...r }));
    d[table].push(...stamped);
    await this.save();
    return stamped;
  }

  async saveReading({ reading, weather, decisions, actions }) {
    const [row] = await this.insert('readings', [{ temperature: reading.temperature ?? null,
      humidity: reading.humidity ?? null, test_mode: !!reading.test_mode, payload: reading, weather }]);
    await this.insert('decisions', decisions.map(z => toDecisionRow(row.id, z)));
    if (actions?.length) await this.insert('waterings', actions.map(toWateringRow));
    return row;
  }
  async getLatest() {
    const d = await this.load();
    const reading = newest(d.readings);
    if (!reading) return null;
    return { reading, decisions: d.decisions.filter(x => x.reading_id === reading.id).sort((a, b) => a.zone - b.zone) };
  }
  async getLastWaterTimes() { const d = await this.load(); return lastWaterTimes(d.decisions, d.waterings); }
  async addCommand({ zone, seconds, expiresAt }) {
    const [row] = await this.insert('commands', [{ zone, seconds, status: 'pending', expires_at: expiresAt }]);
    return row;
  }
  async takeCommands() {
    const d = await this.load();
    const now = new Date().toISOString();
    const out = [];
    for (const c of d.commands) {
      if (c.status !== 'pending') continue;
      if (c.expires_at < now) { c.status = 'expired'; continue; }
      c.status = 'sent'; c.sent_at = now; out.push(c);
    }
    await this.save();
    return out;
  }
  async addAttempt(kind, key, ok) { await this.insert('attempts', [{ kind, key, ok }]); }
  async countAttempts(kind, key, sinceIso, ok = null) {
    const d = await this.load();
    return d.attempts.filter(a => a.kind === kind && a.key === key && a.created_at >= sinceIso
      && (ok === null || a.ok === ok)).length;
  }
}

// ---------- Supabase store (REST API) ----------
class SupabaseStore {
  constructor(url, key, fetchImpl = fetch) {
    this.kind = 'supabase';
    this.base = url.replace(/\/+$/, '') + '/rest/v1/';
    this.headers = { apikey: key, 'Content-Type': 'application/json' };
    // Legacy service_role keys are JWTs and also need the Authorization header.
    if (key.startsWith('eyJ')) this.headers.Authorization = `Bearer ${key}`;
    this.fetch = fetchImpl;
  }
  async req(pathAndQuery, { method = 'GET', body, prefer } = {}) {
    const res = await this.fetch(this.base + pathAndQuery, {
      method, body: body === undefined ? undefined : JSON.stringify(body),
      headers: { ...this.headers, ...(prefer && { Prefer: prefer }) },
      signal: AbortSignal.timeout(8000),
    });
    if (!res.ok) throw new Error(`Supabase ${method} ${pathAndQuery.split('?')[0]} failed (${res.status}): ${(await res.text()).slice(0, 200)}`);
    return res.status === 204 ? null : res.json();
  }
  async saveReading({ reading, weather, decisions, actions }) {
    const [row] = await this.req('readings', { method: 'POST', prefer: 'return=representation',
      body: [{ temperature: reading.temperature ?? null, humidity: reading.humidity ?? null,
        test_mode: !!reading.test_mode, payload: reading, weather }] });
    await this.req('decisions', { method: 'POST', body: decisions.map(z => toDecisionRow(row.id, z)) });
    if (actions?.length) await this.req('waterings', { method: 'POST', body: actions.map(toWateringRow) });
    return row;
  }
  async getLatest() {
    const [reading] = await this.req('readings?select=*&order=created_at.desc&limit=1');
    if (!reading) return null;
    const decisions = await this.req(`decisions?select=*&reading_id=eq.${reading.id}&order=zone.asc`);
    return { reading, decisions };
  }
  async getLastWaterTimes() {
    const since = new Date(Date.now() - 24 * 3600e3).toISOString();
    const [decisions, waterings] = await Promise.all([
      this.req(`decisions?select=zone,created_at,water&water=eq.true&created_at=gte.${since}&order=created_at.desc&limit=50`),
      this.req(`waterings?select=zone,created_at&created_at=gte.${since}&order=created_at.desc&limit=50`),
    ]);
    return lastWaterTimes(decisions, waterings);
  }
  async addCommand({ zone, seconds, expiresAt }) {
    const [row] = await this.req('commands', { method: 'POST', prefer: 'return=representation',
      body: [{ zone, seconds, status: 'pending', expires_at: expiresAt }] });
    return row;
  }
  async takeCommands() {
    const now = new Date().toISOString();
    await this.req(`commands?status=eq.pending&expires_at=lt.${now}`, { method: 'PATCH', body: { status: 'expired' } });
    return this.req('commands?status=eq.pending&select=*', { method: 'PATCH', prefer: 'return=representation',
      body: { status: 'sent', sent_at: now } });
  }
  async addAttempt(kind, key, ok) { await this.req('attempts', { method: 'POST', body: [{ kind, key, ok }] }); }
  async countAttempts(kind, key, sinceIso, ok = null) {
    const q = `attempts?select=id&kind=eq.${encodeURIComponent(kind)}&key=eq.${encodeURIComponent(key)}`
      + `&created_at=gte.${sinceIso}${ok === null ? '' : `&ok=eq.${ok}`}&limit=1000`;
    return (await this.req(q)).length;
  }
}

function toDecisionRow(readingId, z) {
  return { reading_id: readingId, zone: z.id, soil: z.soil, raw: z.raw, status: z.status, rule: z.rule,
    water: z.water, seconds: z.seconds, need: z.need, reason: z.reason };
}
function toWateringRow(a) {
  return { zone: Number(a.zone), seconds: Number(a.seconds) || 0, source: String(a.source || 'auto').slice(0, 20),
    test_mode: !!a.test_mode };
}

// ---------- pick a store ----------
let store;
export function getStore() {
  if (store) return store;
  const { SUPABASE_URL, SUPABASE_SECRET_KEY } = process.env;
  if (SUPABASE_URL && SUPABASE_SECRET_KEY) store = new SupabaseStore(SUPABASE_URL, SUPABASE_SECRET_KEY);
  else if (process.env.VERCEL) store = new LocalStore();
  else store = new LocalStore(path.join(process.cwd(), '.data', 'store.json'));
  return store;
}
export function setStoreForTests(s) { store = s; }
export { LocalStore, SupabaseStore };
