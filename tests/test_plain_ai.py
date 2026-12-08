"""Offline tests for the optional plain-AI panel: the LLM client is mocked, no network, no real key."""
import importlib.util
import json
from pathlib import Path

import pytest

from src import demo_guard as dg
from src.copilot import plain_ai

SECRET = "fake-secret-123"
VALID = {"61102020", "84819030"}


def _post_ok(content):
    def post(url, headers, payload, timeout=30):
        assert headers["Authorization"] == f"Bearer {SECRET}" and payload["model"] == plain_ai.MODEL
        return {"choices": [{"message": {"content": content}}]}
    return post


def _guard(cap=5):
    return dg.DemoGuard(daily_cap=cap, session_cap=10, cooldown_s=0)


def test_prompt_is_identical_to_the_measured_baseline_prompt():
    spec = importlib.util.spec_from_file_location("rlb", Path(__file__).resolve().parents[1] / "eval" / "run_llm_baseline.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert plain_ai.PROMPT == mod.PROMPT
    assert plain_ai.MAX_CHARS == mod.MAX_CHARS
    assert plain_ai.digits("6110.20.20") == mod.digits("6110.20.20")


def test_success_marks_invalid_codes():
    out = plain_ai.ask("a valve", VALID, _guard(), SECRET,
                       post=_post_ok(json.dumps({"codes": ["8481.90.30", "6110.20.99", "12"], "confidence": 85})))
    assert [c["valid"] for c in out["codes"]] == [True, False, False]
    assert out["confidence"] == 0.85


def test_description_is_cut_to_2000_chars():
    seen = {}

    def post(url, headers, payload, timeout=30):
        seen["p"] = payload["messages"][0]["content"]
        return {"choices": [{"message": {"content": '{"codes": ["8481.90.30"], "confidence": 0.5}'}}]}
    plain_ai.ask("x" * 5000, VALID, _guard(), SECRET, post=post)
    assert seen["p"] == plain_ai.PROMPT + "x" * 2000


def test_api_error_gives_fixed_message_without_raw_text_or_key():
    def post(url, headers, payload, timeout=30):
        raise RuntimeError(f"HTTP 429 quota exceeded for {SECRET}")
    with pytest.raises(plain_ai.PlainAIError) as e:
        plain_ai.ask("a valve", VALID, _guard(), SECRET, post=post)
    assert str(e.value) == dg.MSG_ERROR and SECRET not in str(e.value) and "429" not in str(e.value)


def test_bad_json_and_empty_codes_give_fixed_message():
    for content in ("not json", '{"codes": [], "confidence": 0.5}'):
        with pytest.raises(plain_ai.PlainAIError) as e:
            plain_ai.ask("a valve", VALID, _guard(), SECRET, post=_post_ok(content))
        assert str(e.value) == dg.MSG_ERROR


def test_daily_cap_blocks_before_any_request_is_sent():
    sent = []

    def post(*a, **k):
        sent.append(1)
        return {"choices": [{"message": {"content": '{"codes": ["8481.90.30"], "confidence": 0.5}'}}]}
    g = _guard(cap=1)
    plain_ai.ask("a valve", VALID, g, SECRET, post=post)
    with pytest.raises(plain_ai.PlainAIError) as e:
        plain_ai.ask("a valve", VALID, g, SECRET, post=post)
    assert str(e.value) == dg.MSG_DAILY and len(sent) == 1
