// Runs the website + /api/reading on your laptop, no Vercel account needed.
//   npm run local        then open http://localhost:3000
// It behaves like Vercel for this project: static files from the project
// folder, and files in api/ as endpoints.

import http from 'node:http';
import { readFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const PORT = Number(process.env.PORT || 3000);
process.chdir(ROOT); // api code reads files relative to the project root, like on Vercel
try { process.loadEnvFile(path.join(ROOT, '.env')); console.log('Loaded settings from .env'); }
catch { console.log('No .env file: using defaults (no Supabase, no Gemini, no device key)'); }

const TYPES = { '.html': 'text/html; charset=utf-8', '.csv': 'text/csv; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8', '.json': 'application/json', '.css': 'text/css', '.webmanifest': 'application/manifest+json', '.png': 'image/png', '.svg': 'image/svg+xml' };
const STATIC_OK = new Set(['.html', '.csv', '.css', '.png', '.jpg', '.svg', '.ico', '.webmanifest', '.json']);
const STATIC_JS_OK = new Set(['app.js', 'chat.js', 'sw.js']); // browser scripts only, never server code

function addVercelHelpers(res) {
  res.status = code => { res.statusCode = code; return res; };
  res.json = obj => {
    res.setHeader('Content-Type', 'application/json');
    res.end(JSON.stringify(obj, null, 2));
    return res;
  };
}

async function readBody(req) {
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const text = Buffer.concat(chunks).toString('utf8');
  if (!text) return undefined;
  try { return JSON.parse(text); } catch { return text; }
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, `http://localhost:${PORT}`);
  addVercelHelpers(res);
  try {
    const apiMatch = url.pathname.match(/^\/api\/([a-z0-9_-]+)$/i);
    if (apiMatch) {
      const file = path.join(ROOT, 'api', `${apiMatch[1]}.js`);
      const mod = await import(pathToFileURL(file).href).catch(() => null);
      if (!mod) return res.status(404).json({ ok: false, error: 'No such endpoint' });
      req.body = await readBody(req);
      req.query = Object.fromEntries(url.searchParams);
      await mod.default(req, res);
      console.log(`${req.method} ${url.pathname} -> ${res.statusCode}`);
      return;
    }

    const rel = url.pathname === '/' ? 'index.html' : decodeURIComponent(url.pathname.slice(1));
    const file = path.resolve(ROOT, rel);
    const ext = path.extname(file);
    const okJs = ext === '.js' && STATIC_JS_OK.has(rel);
    const blocked = rel.startsWith('.') || rel.includes('/.') || rel.startsWith('server/') || rel.startsWith('firmware/') || rel === 'package.json' || rel === 'vercel.json';
    if (!file.startsWith(ROOT + path.sep) || blocked || !(STATIC_OK.has(ext) || okJs)) {
      res.statusCode = 404; return res.end('Not found');
    }
    const data = await readFile(file);
    res.setHeader('Content-Type', TYPES[ext] || 'application/octet-stream');
    res.end(data);
  } catch (err) {
    if (err.code === 'ENOENT') { res.statusCode = 404; return res.end('Not found'); }
    console.error(err);
    if (!res.headersSent) res.status(500).json({ ok: false, error: err.message });
  }
});

server.listen(PORT, () => {
  console.log(`AquaPulse running at http://localhost:${PORT}`);
  console.log(`Endpoint: http://localhost:${PORT}/api/reading`);
  console.log('Stop with Ctrl+C');
});
