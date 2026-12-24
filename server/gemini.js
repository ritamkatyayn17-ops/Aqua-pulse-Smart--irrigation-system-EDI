// Gemini (free tier) through Google's Interactions API.
// Model name comes from GEMINI_MODEL (default in server/config.js), so it can be
// changed without touching code if Google renames models.
// store:false asks Google not to keep the conversation for later retrieval.
// NOTE: on the free tier Google may use prompts to improve its products, so the
// chat only ever sends plant readings, never personal data.

import { CHAT } from './config.js';

const URL_ = 'https://generativelanguage.googleapis.com/v1beta/interactions';

export class GeminiUnavailable extends Error {}

export async function askGemini({ system, input, schema = null, maxTokens = 300, fetchImpl = fetch }) {
  const key = process.env.GEMINI_API_KEY;
  if (!key) throw new GeminiUnavailable('GEMINI_API_KEY is not set');
  const body = {
    model: CHAT.model,
    input,
    system_instruction: system,
    generation_config: { max_output_tokens: maxTokens },
    store: false,
  };
  if (schema) body.response_format = { type: 'text', mime_type: 'application/json', schema };

  let res;
  try {
    res = await fetchImpl(URL_, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'x-goog-api-key': key },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(CHAT.timeoutMs),
    });
  } catch (err) {
    throw new GeminiUnavailable(`Gemini not reachable: ${err.message}`);
  }
  const text = await res.text();
  let data;
  try { data = JSON.parse(text); } catch { throw new GeminiUnavailable(`Gemini returned non-JSON (HTTP ${res.status})`); }
  if (!res.ok) throw new GeminiUnavailable(`Gemini HTTP ${res.status}: ${data?.error?.message ?? ''}`.trim());
  if (data.status === 'failed' || (Array.isArray(data.errors) && data.errors.length)) {
    throw new GeminiUnavailable(`Gemini failed: ${data.errors?.[0]?.message ?? 'unknown error'}`);
  }
  const out = extractText(data);
  if (!out) throw new GeminiUnavailable('Gemini returned no text');
  if (!schema) return out;
  try { return JSON.parse(out); } catch { throw new GeminiUnavailable('Gemini returned invalid JSON'); }
}

// Text lives in steps[] where type == "model_output" -> content[] -> text.
export function extractText(data) {
  if (typeof data?.output_text === 'string' && data.output_text) return data.output_text.trim();
  const parts = [];
  for (const step of data?.steps ?? []) {
    if (step?.type !== 'model_output') continue;
    for (const c of step.content ?? []) if (typeof c?.text === 'string') parts.push(c.text);
  }
  return parts.join('').trim();
}
