"""End-to-end app tests with Streamlit's AppTest. No network: the AI client is mocked. Fake keys only."""
import json
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from src import demo_guard as dg
from src.copilot import plain_ai

APP = str(Path(__file__).resolve().parents[1] / "app.py")
SECRET = "fake-secret-abc"
DESC = "Men's knit pullover of 100% cotton, with ribbed collar, cuffs and hem."


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for n in ("COPILOT_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY", "DEMO_DAILY_LLM_CAP", "DEMO_SESSION_LLM_CAP", "DEMO_COOLDOWN_SECONDS"):
        monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(dg, "_GUARD", None)


def _texts(at):
    out = [m.value for m in at.markdown] + [m.value for m in at.info] + [m.value for m in at.warning] + [m.value for m in at.caption]
    out += [w.value for w in at.get("write")] if hasattr(at, "get") else []
    return "\n".join(str(x) for x in out)


def _classify(secret=None):
    at = AppTest.from_file(APP, default_timeout=180)
    if secret:
        at.secrets["COPILOT_API_KEY"] = secret
    at.run()
    at.text_area(key="desc").set_value(DESC)
    next(b for b in at.button if "Suggest codes" in b.label).click()
    at.run()
    return at


def _ask(at):
    next(b for b in at.button if b.key == "plain_ai_btn").click()
    at.run()
    return at


def test_no_key_loads_and_classifies_and_says_so():
    at = _classify()
    assert not at.exception
    txt = _texts(at)
    assert "running without the AI model" in txt
    assert not [b for b in at.button if b.key == "plain_ai_btn"]
    assert "Suggested tariff codes" in txt


def test_key_present_shows_note_and_mocked_answer(monkeypatch):
    seen = {}

    def post(url, headers, payload, timeout=30):
        seen["auth"] = headers["Authorization"]
        return {"choices": [{"message": {"content": json.dumps({"codes": ["6110.20.20", "6110.20.99", "6110.30.30"], "confidence": 0.9})}}]}
    monkeypatch.setattr(plain_ai, "_post", post)
    at = _ask(_classify(secret=SECRET))
    assert not at.exception
    txt = _texts(at)
    assert "may use what you type" in txt and "slow" in txt
    assert "6110.20.20" in txt and plain_ai.MODEL in txt
    assert seen["auth"] == f"Bearer {SECRET}"
    assert SECRET not in txt


def test_api_error_falls_back_with_fixed_message(monkeypatch):
    def post(*a, **k):
        raise RuntimeError(f"HTTP 503 raw provider text with {SECRET}")
    monkeypatch.setattr(plain_ai, "_post", post)
    at = _ask(_classify(secret=SECRET))
    assert not at.exception
    txt = _texts(at)
    assert dg.MSG_ERROR in txt and "HTTP 503" not in txt and "raw provider" not in txt and SECRET not in txt
    assert "Suggested tariff codes" in txt     # the copilot's own answer is still there


def test_daily_cap_reached_sends_nothing(monkeypatch):
    sent = []
    monkeypatch.setattr(plain_ai, "_post", lambda *a, **k: sent.append(1))
    monkeypatch.setenv("DEMO_DAILY_LLM_CAP", "0")
    at = _ask(_classify(secret=SECRET))
    assert not at.exception and not sent
    assert dg.MSG_DAILY in _texts(at)


def test_session_cap_and_cooldown(monkeypatch):
    monkeypatch.setattr(plain_ai, "_post", lambda *a, **k: {"choices": [{"message": {"content": '{"codes": ["6110.20.20"], "confidence": 0.5}'}}]})
    monkeypatch.setenv("DEMO_SESSION_LLM_CAP", "1")
    monkeypatch.setenv("DEMO_COOLDOWN_SECONDS", "0")
    at = _ask(_classify(secret=SECRET))
    assert "6110.20.20" in _texts(at)
    btn = next(b for b in at.button if b.key == "plain_ai_btn")
    assert btn.disabled          # session cap of 1 used up
