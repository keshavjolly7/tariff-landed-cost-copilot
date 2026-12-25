"""Eval script writes a pending status when no key is present. No API calls."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_rerank_eval_pending_without_key(tmp_path, monkeypatch):
    env = os.environ.copy()
    for k in ("ANTHROPIC_API_KEY", "COPILOT_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        env.pop(k, None)
    # Run in-process so we do not depend on a second interpreter path.
    sys.path.insert(0, str(ROOT))
    from eval import run_rerank_eval as ev

    monkeypatch.setattr(ev, "available_provider_name", lambda: None)
    status_path = tmp_path / "rerank_eval_status.json"
    monkeypatch.setattr(ev, "STATUS_PATH", status_path)
    monkeypatch.setattr(ev, "OUT_DIR", tmp_path)
    ev.main([])
    data = json.loads(status_path.read_text())
    assert data["status"] == "pending"
    assert data["n_test_expected"] == 494
    assert "accuracy" not in json.dumps(data).lower() or "No accuracy numbers" in data["note"]
    assert "rerank" not in data
