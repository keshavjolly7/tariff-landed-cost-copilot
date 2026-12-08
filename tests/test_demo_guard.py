"""Offline tests for the public-demo limits (src/demo_guard.py). No network, no key."""
from src import demo_guard as dg


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_daily_cap_counts_requests_and_blocks_at_cap():
    g = dg.DemoGuard(daily_cap=3, session_cap=10, cooldown_s=0, clock=Clock())
    assert [g.take_request() for _ in range(5)] == [True, True, True, False, False]
    assert g.daily_used == 3
    ok, msg = g.check_question({})
    assert not ok and msg == dg.MSG_DAILY


def test_daily_counter_resets_on_new_pacific_day():
    c = Clock()
    g = dg.DemoGuard(daily_cap=1, cooldown_s=0, clock=c)
    assert g.take_request() and not g.take_request()
    c.t += 86400
    assert g.take_request()


def test_session_cap_and_cooldown():
    c = Clock()
    g = dg.DemoGuard(daily_cap=100, session_cap=2, cooldown_s=8, clock=c)
    s = {}
    assert g.check_question(s) == (True, None)
    g.begin_question(s)
    assert g.check_question(s) == (False, dg.MSG_COOLDOWN)
    c.t += 9
    assert g.check_question(s) == (True, None)
    g.begin_question(s)
    c.t += 9
    assert g.check_question(s) == (False, dg.MSG_SESSION)
    assert g.session_left(s) == 0
    # another visitor is unaffected
    assert g.check_question({}) == (True, None)


def test_settings_defaults_and_overrides(monkeypatch):
    for n in ("DEMO_DAILY_LLM_CAP", "DEMO_SESSION_LLM_CAP", "DEMO_COOLDOWN_SECONDS"):
        monkeypatch.delenv(n, raising=False)
    assert dg.caps_from_settings() == (150, 10, 8.0)
    monkeypatch.setenv("DEMO_DAILY_LLM_CAP", "40")
    monkeypatch.setenv("DEMO_SESSION_LLM_CAP", "abc")   # bad value -> default
    monkeypatch.setenv("DEMO_COOLDOWN_SECONDS", "2.5")
    assert dg.caps_from_settings() == (40, 10, 2.5)


def test_key_comes_from_env_when_no_secrets_file(monkeypatch):
    monkeypatch.delenv("COPILOT_API_KEY", raising=False)
    assert dg.get_api_key() is None
    monkeypatch.setenv("COPILOT_API_KEY", "fake-key-for-test")
    assert dg.get_api_key() == "fake-key-for-test"
    monkeypatch.setenv("COPILOT_API_KEY", "")
    assert dg.get_api_key() is None


def test_fixed_messages_contain_no_key_or_error_detail():
    for m in (dg.MSG_DAILY, dg.MSG_SESSION, dg.MSG_COOLDOWN, dg.MSG_ERROR):
        low = m.lower().replace("no-key", "")
        assert "http" not in low and "key" not in low and "error" not in low
