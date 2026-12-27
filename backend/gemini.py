"""Gemini (free tier) through Google's Interactions API.
The model name comes from GEMINI_MODEL (default in backend/config.py), so it can
be changed without touching code if Google renames models.
store:false asks Google not to keep the conversation for later retrieval.
NOTE: on the free tier Google may use prompts to improve its products, so the
chat only ever sends plant readings, never personal data."""
import json
import os

from . import net
from .config import CHAT

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


class GeminiUnavailable(Exception):
    pass


def ask_gemini(system, input, schema=None, max_tokens=300, http=None):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise GeminiUnavailable("GEMINI_API_KEY is not set")
    body = {
        "model": CHAT["model"],
        "input": input,
        "system_instruction": system,
        "generation_config": {"max_output_tokens": max_tokens},
        "store": False,
    }
    if schema:
        body["response_format"] = {"type": "text", "mime_type": "application/json", "schema": schema}
    try:
        r = (http or net.request)(URL, method="POST", headers={"x-goog-api-key": key}, body=body,
                                  timeout=CHAT["timeoutSeconds"])
    except Exception as err:
        raise GeminiUnavailable("Gemini not reachable: %s" % err)
    try:
        data = json.loads(r.text)
    except (TypeError, ValueError):
        raise GeminiUnavailable("Gemini returned non-JSON (HTTP %s)" % r.status)
    if not r.ok:
        message = ((data or {}).get("error") or {}).get("message", "") if isinstance(data, dict) else ""
        raise GeminiUnavailable(("Gemini HTTP %s: %s" % (r.status, message)).strip())
    if data.get("status") == "failed" or data.get("errors"):
        errors = data.get("errors") or [{}]
        raise GeminiUnavailable("Gemini failed: %s" % (errors[0].get("message") or "unknown error"))
    out = extract_text(data)
    if not out:
        raise GeminiUnavailable("Gemini returned no text")
    if not schema:
        return out
    try:
        return json.loads(out)
    except ValueError:
        raise GeminiUnavailable("Gemini returned invalid JSON")


def extract_text(data):
    """Text lives in steps[] where type == "model_output" -> content[] -> text."""
    if isinstance(data, dict) and isinstance(data.get("output_text"), str) and data["output_text"]:
        return data["output_text"].strip()
    parts = []
    for step in (data or {}).get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for c in step.get("content") or []:
            if isinstance(c, dict) and isinstance(c.get("text"), str):
                parts.append(c["text"])
    return "".join(parts).strip()
