"""demo_guard.py - limits for the public live demo, so a shared free API key cannot be drained.

The AI mode of the public demo uses a free Gemini key stored as a private Streamlit secret.
Anyone on the internet can open the link, so three limits apply and nothing else is changed:

  * a daily cap on model requests across ALL visitors (default 150, secret/env DEMO_DAILY_LLM_CAP);
  * a per-session cap on AI answers (default 10, DEMO_SESSION_LLM_CAP);
  * a short cooldown between AI answers in one session (default 8 s, DEMO_COOLDOWN_SECONDS).

When any limit is reached, or the model errors or times out, the caller falls back to the no-key
mode and shows one of the fixed messages below. Raw provider errors and the key are never shown.

This file has no Streamlit import at module level, so it is unit-tested offline
(tests/test_demo_guard.py). The daily counter lives in memory: it resets when the app restarts.
The key is read from st.secrets first, then the environment (local runs), and is never logged.
"""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone

DEFAULT_DAILY_CAP = 150
DEFAULT_SESSION_CAP = 10
DEFAULT_COOLDOWN_S = 8.0

# Fixed, key-free wording. Nothing from a provider error is ever added to these.
MSG_DAILY = "The shared daily limit for the AI model was reached, so this answer uses the no-key mode. It resets tomorrow."
MSG_SESSION = "You have used the AI model the maximum number of times for this visit, so this answer uses the no-key mode."
MSG_COOLDOWN = "Please wait a few seconds between AI questions. This answer uses the no-key mode."
MSG_ERROR = "The AI model did not answer (it may be slow or busy), so this answer uses the no-key mode."
FREE_TIER_NOTE = (
    "The AI model is Google's free Gemini tier. It can be slow, and Google may use what you type "
    "to improve its products, so do not enter confidential data."
)
NO_KEY_NOTE = "This live demo is running without the AI model. Everything below is computed by the app's own code and data."


def _secret(name: str):
    """Read one setting: Streamlit secrets first, then the environment. Never raises."""
    try:
        import streamlit as st

        val = st.secrets.get(name)  # raises if there is no secrets file; handled below
        if val not in (None, ""):
            return str(val)
    except Exception:  # no secrets file, or not running under Streamlit
        pass
    val = os.environ.get(name)
    return val if val not in (None, "") else None


get_setting = _secret   # public name: any setting (key, model, caps), secrets first then environment


def secret_source(name: str) -> str | None:
    """'secrets', 'env' or None. Used only to decide whether Gemini defaults apply."""
    try:
        import streamlit as st

        if st.secrets.get(name) not in (None, ""):
            return "secrets"
    except Exception:
        pass
    return "env" if os.environ.get(name) else None


def _int_setting(name: str, default: int) -> int:
    raw = _secret(name)
    try:
        val = int(str(raw).strip())
        return val if val >= 0 else default
    except (TypeError, ValueError):
        return default


def get_api_key() -> str | None:
    return _secret("COPILOT_API_KEY")


def caps_from_settings() -> tuple[int, int, float]:
    try:
        cd = float(str(_secret("DEMO_COOLDOWN_SECONDS")).strip())
        cd = cd if cd >= 0 else DEFAULT_COOLDOWN_S
    except (TypeError, ValueError):
        cd = DEFAULT_COOLDOWN_S
    return _int_setting("DEMO_DAILY_LLM_CAP", DEFAULT_DAILY_CAP), _int_setting("DEMO_SESSION_LLM_CAP", DEFAULT_SESSION_CAP), cd


def _quota_day(now: float) -> str:
    """Gemini's free quota resets at midnight US Pacific, so count days in Pacific time."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.fromtimestamp(now, ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")
    except Exception:  # no tz database: fall back to a fixed UTC-8
        return (datetime.fromtimestamp(now, timezone.utc) - timedelta(hours=8)).strftime("%Y-%m-%d")


class DemoGuard:
    """Shared by all visitors (one instance per server process). Thread-safe."""

    def __init__(self, daily_cap=DEFAULT_DAILY_CAP, session_cap=DEFAULT_SESSION_CAP,
                 cooldown_s=DEFAULT_COOLDOWN_S, clock=time.time):
        self.daily_cap, self.session_cap, self.cooldown_s = int(daily_cap), int(session_cap), float(cooldown_s)
        self._clock = clock
        self._lock = threading.Lock()
        self._day = _quota_day(clock())
        self._used = 0

    # ---- daily, across all visitors (counts model requests, the thing the quota limits)
    def _roll(self) -> None:
        today = _quota_day(self._clock())
        if today != self._day:
            self._day, self._used = today, 0

    @property
    def daily_used(self) -> int:
        with self._lock:
            self._roll()
            return self._used

    def take_request(self) -> bool:
        """Reserve one model request. False when the daily cap is reached (nothing is sent)."""
        with self._lock:
            self._roll()
            if self._used >= self.daily_cap:
                return False
            self._used += 1
            return True

    # ---- per session (pass st.session_state or any dict)
    def check_question(self, session: dict) -> tuple[bool, str | None]:
        """(allowed, fixed_message). Does not consume anything."""
        with self._lock:
            self._roll()
            if self._used >= self.daily_cap:
                return False, MSG_DAILY
        if int(session.get("_llm_questions", 0)) >= self.session_cap:
            return False, MSG_SESSION
        last = session.get("_llm_last_ts")
        if last is not None and self._clock() - float(last) < self.cooldown_s:
            return False, MSG_COOLDOWN
        return True, None

    def begin_question(self, session: dict) -> None:
        session["_llm_questions"] = int(session.get("_llm_questions", 0)) + 1
        session["_llm_last_ts"] = self._clock()

    def session_left(self, session: dict) -> int:
        return max(0, self.session_cap - int(session.get("_llm_questions", 0)))


_GUARD: DemoGuard | None = None
_GUARD_LOCK = threading.Lock()


def shared_guard() -> DemoGuard:
    """One guard per server process (all visitors share it). Caps are read once, at first use."""
    global _GUARD
    with _GUARD_LOCK:
        if _GUARD is None:
            d, s, c = caps_from_settings()
            _GUARD = DemoGuard(d, s, c)
        return _GUARD
