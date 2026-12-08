"""plain_ai.py - optional "ask a plain AI model" panel for the live demo.

It sends the product description to a general AI model (Gemini free tier) with the SAME prompt and the
SAME 2,000-character cut that eval/run_llm_baseline.py used for the measured comparison in the README,
then checks each code the model gives against the official HTS schedule loaded in the app.
It changes no classifier, score or measured number. It exists so a visitor can see the difference
between a plain model's answer and the copilot's answer (rulings cited, code checked, score shown).

Never needs a key to load. Without a key the app does not call this module at all.
A single attempt is made (no retries) with a 30 s timeout. Any problem becomes PlainAIError with a fixed
message: raw provider text and the key are never returned or shown.
"""
from __future__ import annotations

import json
import re
import urllib.request

from src import demo_guard

MODEL = "gemini-3.5-flash-lite"
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
MAX_CHARS = 2000      # same cut the copilot applies (HybridConfig.max_chars)
TIMEOUT_S = 30

# Copied verbatim from eval/run_llm_baseline.py (tests/test_plain_ai.py fails if the two ever differ).
PROMPT = (
    "You are a customs classification assistant. Below is the text of a product description "
    "from a US customs ruling request. Give your three best guesses for the US Harmonized "
    "Tariff Schedule (HTSUS) 8-digit code, best guess first, written as XXXX.XX.XX. Then give "
    "your confidence, from 0 to 1, that your FIRST code is exactly right at the 8-digit level.\n"
    'Reply with JSON only, in this form: {"codes": ["XXXX.XX.XX", "XXXX.XX.XX", "XXXX.XX.XX"], '
    '"confidence": 0.0}\n\n'
    "Product description:\n"
)


class PlainAIError(RuntimeError):
    """Always carries a fixed, key-free message."""


def digits(code: str) -> str:
    return re.sub(r"\D", "", str(code or ""))


def parse_answer(content: str) -> dict | None:
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip())
    try:
        obj = json.loads(t)
        codes = [str(c) for c in obj.get("codes", [])][:3]
        conf = obj.get("confidence")
        conf = float(conf) if conf is not None else None
        if conf is not None and conf > 1:
            conf = conf / 100.0
        if conf is not None and not 0 <= conf <= 1:
            conf = None
        return {"codes": codes, "confidence": conf} if codes else None
    except Exception:
        return None


def valid_8digit_codes(schedule) -> set[str]:
    """Same definition as eval/run_llm_baseline.py::valid_code_sets (8-digit level)."""
    return {line.hts_digits[:8] for line in schedule.rows if len(line.hts_digits) >= 8}


def _post(url: str, headers: dict, payload: dict, timeout: int = TIMEOUT_S) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def ask(description: str, valid8: set[str], guard: "demo_guard.DemoGuard", key: str, model: str = MODEL,
        post=None) -> dict:
    """Return {"codes": [{"code", "valid"}], "confidence": float|None, "model": str}.
    Raises PlainAIError(<fixed message>) when the daily cap is reached or the call fails."""
    if not guard.take_request():
        raise PlainAIError(demo_guard.MSG_DAILY)
    payload = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": PROMPT + description[:MAX_CHARS]}],
    }
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    post = post or _post
    try:
        data = post(f"{BASE_URL}/chat/completions", headers, payload)
        parsed = parse_answer(data["choices"][0]["message"].get("content") or "")
    except Exception:  # network, timeout, HTTP error, bad JSON: never surface the text
        raise PlainAIError(demo_guard.MSG_ERROR) from None
    if parsed is None:
        raise PlainAIError(demo_guard.MSG_ERROR)
    codes = [{"code": c, "valid": digits(c)[:8] in valid8 and len(digits(c)) >= 8} for c in parsed["codes"]]
    return {"codes": codes, "confidence": parsed["confidence"], "model": model}
