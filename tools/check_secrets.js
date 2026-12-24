// Scans every file git would publish (tracked + new, not ignored) AND the
// branch's commit history for things that look like real keys or passwords.
//   npm run check:secrets
import { execSync } from 'node:child_process';
import { readFileSync, existsSync } from 'node:fs';

const PATTERNS = [
  [/sb_secret_[A-Za-z0-9_-]{10,}/, 'Supabase secret key'],
  [/sb_publishable_[A-Za-z0-9_-]{10,}/, 'Supabase publishable key'],
  [/eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}/, 'JWT (e.g. legacy Supabase key)'],
  [/AIza[0-9A-Za-z_-]{30,}/, 'Google/Gemini API key'],
  [/^(SUPABASE_SECRET_KEY|GEMINI_API_KEY|WATER_PIN)=(?!\s*$).+/m, 'secret value in an env-style file'],
  [/^DEVICE_KEY=(?!change-me|\s*$).+/m, 'device key value in an env-style file'],
];
// Only checked in firmware/ (tests use obviously fake values like "k123").
const FIRMWARE_PATTERNS = [
  [/WIFI_PASSWORD\s*=\s*"(?!your-hotspot-password"|")[^"]+"/, 'WiFi password'],
  [/DEVICE_KEY\s*=\s*"(?!same-value-as-DEVICE_KEY-in-Vercel"|")[^"]+"/, 'device key in firmware config'],
];
const ALLOW = new Set(['tools/check_secrets.js']);

const files = execSync('git ls-files --cached --others --exclude-standard', { encoding: 'utf8' })
  .split('\n').filter(Boolean).filter(f => !ALLOW.has(f) && existsSync(f));
const problems = [];
for (const f of files) {
  if (/\.(png|jpg|ico)$/.test(f)) continue;
  const text = readFileSync(f, 'utf8');
  const pats = f.startsWith('firmware/') ? [...PATTERNS, ...FIRMWARE_PATTERNS] : PATTERNS;
  for (const [re, what] of pats) if (re.test(text)) problems.push(`${f}: ${what}`);
}

// History of this branch (everything that would be pushed).
let history = '';
try { history = execSync('git log -p --all -- . ":(exclude)tools/check_secrets.js" ":(exclude)irrigation_dataset.csv"', { encoding: 'utf8', maxBuffer: 64e6 }); } catch { /* no git */ }
for (const [re, what] of PATTERNS.slice(0, 4)) if (re.test(history)) problems.push(`git history: ${what}`);

const mustIgnore = ['.env', 'firmware/config.py', '.data/store.json'];
for (const f of mustIgnore) {
  try { execSync(`git check-ignore -q ${f}`); } catch { problems.push(`${f} is NOT git-ignored`); }
}
const tracked = execSync('git ls-files', { encoding: 'utf8' }).split('\n');
for (const f of mustIgnore) if (tracked.includes(f)) problems.push(`${f} is tracked by git!`);

if (problems.length) {
  console.log('POSSIBLE SECRETS FOUND:\n - ' + problems.join('\n - '));
  process.exit(1);
}
console.log(`No secrets found in ${files.length} publishable files or git history. .env, firmware/config.py and .data/ are git-ignored.`);
