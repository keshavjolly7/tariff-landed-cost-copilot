#!/usr/bin/env python3
"""Evaluate the retrieval-plus-LLM reranker on the same 494 held-out rulings.

Protocol matches the rest of the repo: train on rulings dated before 2026-07-01,
test on the 494 single-code letters dated 2026-07-01 to 2026-10-09, with tariff
codes, headings, chapters and ruling numbers already removed from the text.

    export ANTHROPIC_API_KEY=...          # preferred; never written to any file
    # or: export COPILOT_API_KEY=...      # existing Gemini provider
    python eval/run_rerank_eval.py
    python eval/run_rerank_eval.py --score-only

Without a key the script writes outputs/rerank_eval_status.json with status
"pending" and does not invent accuracy numbers. Cached replies live in
eval/cache/rerank_<provider>_<model>.jsonl.

--score-only never calls the API, so it needs no key: it reads the cached
replies for --provider/--model (default gemini / gemini-3.5-flash-lite).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.run_llm_baseline import (  # noqa: E402
    hit,
    mcnemar_exact,
    tally,
    test_set_and_train,
    valid_code_sets,
    validity,
)
from src.classify.evaluate import FINAL_CONFIG  # noqa: E402
from src.classify.hybrid import HybridClassifier  # noqa: E402
from src.classify.providers import (  # noqa: E402
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_GEMINI_MODEL,
    ProviderError,
    available_provider_name,
    get_provider,
)
from src.classify.rerank import PROMPT_VERSION, RetrievalReranker  # noqa: E402
from src.tariff.schedule import TariffSchedule  # noqa: E402

CACHE_DIR = ROOT / "eval" / "cache"
OUT_DIR = ROOT / "outputs"
STATUS_PATH = OUT_DIR / "rerank_eval_status.json"


class CachedRun:
    """Names the provider and model of a cached run without needing an API key.

    Used by --score-only, which never sends a request.
    """

    def __init__(self, name: str, model: str | None = None):
        chosen = (name or "").strip().lower()
        if chosen in {"gemini", "google"}:
            self.name = "gemini"
            self.model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
        elif chosen == "anthropic":
            self.name = "anthropic"
            self.model = model or os.environ.get("ANTHROPIC_MODEL") or DEFAULT_ANTHROPIC_MODEL
        else:
            raise ProviderError(f"Unknown provider for --score-only: {name!r}. Use gemini or anthropic.")

    def complete(self, prompt: str) -> str:  # pragma: no cover - never called when scoring
        raise ProviderError("--score-only does not call the API.")


def cache_path(provider: str, model: str) -> Path:
    safe = "".join(ch if ch.isalnum() or ch in "-._" else "_" for ch in f"{provider}_{model}")
    return CACHE_DIR / f"rerank_{safe}.jsonl"


def write_status(payload: dict) -> None:
    OUT_DIR.mkdir(exist_ok=True)
    STATUS_PATH.write_text(json.dumps(payload, indent=2) + "\n")


def pending_status(reason: str) -> dict:
    return {
        "status": "pending",
        "reason": reason,
        "n_test_expected": 494,
        "protocol": (
            "train before 2026-07-01; test on 494 single-code letters dated "
            "2026-07-01..2026-10-09; same split as outputs/accuracy.json"
        ),
        "reproduce": "python eval/run_rerank_eval.py",
        "output_file": "outputs/rerank_eval_status.json",
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": "No accuracy numbers are reported until a full 494-letter run finishes.",
    }


def collect(reranker: RetrievalReranker, rows: list[dict], path: Path, score_only: bool) -> dict[str, dict]:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache = load_cache_rerank(path)
    todo = [r for r in rows if r["ruling_number"] not in cache]
    print(f"{path.name}: {len(rows) - len(todo)} cached, {len(todo)} to request", flush=True)
    if score_only or not todo:
        return cache
    with path.open("a", encoding="utf-8") as f:
        for i, r in enumerate(todo, 1):
            out = reranker.suggest(r["query"])
            rec = {
                "ruling_number": r["ruling_number"],
                "prompt_version": PROMPT_VERSION,
                "provider": out.get("provider"),
                "model": out.get("model"),
                "requested_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "raw": out.get("raw"),
                "parsed": out.get("parsed"),
                "codes": out.get("codes") or [],
                "suggestions_8digit": out.get("suggestions_8digit") or [],
                "dropped_invalid": out.get("dropped_invalid") or [],
                "provider_error": out.get("provider_error"),
            }
            f.write(json.dumps(rec) + "\n")
            f.flush()
            cache[r["ruling_number"]] = rec
            if i % 10 == 0:
                print(f"  {i}/{len(todo)} requested", flush=True)
    return cache


def load_cache_rerank(path: Path) -> dict[str, dict]:
    cache: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec.get("prompt_version") == PROMPT_VERSION:
                    cache[rec["ruling_number"]] = rec
    return cache


def paired_against(cases: list[dict], left: str, right: str) -> dict:
    out = {}
    rng_cases = cases
    import random
    rng = random.Random(20261224)
    for n in (8, 6, 4):
        for k in (1, 3):
            a = [hit(x["truth"], x[left]["codes"], n, k) for x in rng_cases]
            b = [hit(x["truth"], x[right]["codes"], n, k) for x in rng_cases]
            a_only = sum(x and not y for x, y in zip(a, b))
            b_only = sum(y and not x for x, y in zip(a, b))
            diffs = [int(x) - int(y) for x, y in zip(a, b)]
            boots = sorted(sum(diffs[rng.randrange(len(diffs))] for _ in diffs) / len(diffs) for _ in range(2000))
            out[f"top{k}_{n}"] = {
                "n": len(rng_cases),
                f"{left}_correct": sum(a),
                f"{right}_correct": sum(b),
                f"{left}_only_correct": a_only,
                f"{right}_only_correct": b_only,
                f"gap_{left}_minus_{right}_points": round(100 * (sum(a) - sum(b)) / len(rng_cases), 2),
                "gap_bootstrap_95ci_points": [round(100 * boots[49], 2), round(100 * boots[1949], 2)],
                "mcnemar_exact_p": round(mcnemar_exact(a_only, b_only), 6),
            }
    return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", default=None, help="anthropic (preferred) or gemini")
    ap.add_argument("--model", default=None)
    ap.add_argument("--score-only", action="store_true")
    args = ap.parse_args(argv)

    train_all, test = test_set_and_train()
    assert len(test) == 494, f"expected the repo's 494 held-out letters, got {len(test)}"

    provider_name = args.provider or available_provider_name()
    if args.score_only and not provider_name:
        # Scoring reads the cache only; the published run used Gemini.
        provider_name = "gemini"
    if not args.score_only and not provider_name:
        status = pending_status("No ANTHROPIC_API_KEY or COPILOT_API_KEY is set in this environment.")
        write_status(status)
        print(json.dumps(status, indent=2))
        return

    try:
        if args.score_only:
            provider = CachedRun(provider_name, args.model)
        else:
            provider = get_provider(provider_name, **({"model": args.model} if args.model else {}))
    except ProviderError as e:
        status = pending_status(str(e))
        write_status(status)
        print(json.dumps(status, indent=2))
        return

    schedule = TariffSchedule()
    catalog = schedule.article_catalog(8)
    hybrid = HybridClassifier(FINAL_CONFIG, catalog).fit(train_all)
    reranker = RetrievalReranker(hybrid, schedule, provider)
    path = cache_path(provider.name, provider.model)
    answers = collect(reranker, test, path, args.score_only)
    done = [r for r in test if r["ruling_number"] in answers]
    if len(done) != 494:
        status = pending_status(
            f"Only {len(done)} of 494 letters have cached reranker answers; scoring is withheld until the run is complete."
        )
        status["n_cached"] = len(done)
        write_status(status)
        print(json.dumps(status, indent=2))
        return

    # Copilot predictions on the same split.
    copilot = {}
    for r in test:
        p = hybrid.suggest(r["query"], top_n=3, explain=False)
        copilot[r["ruling_number"]] = {"codes": [s["hts"] for s in p["suggestions_8digit"]]}

    plain = {}
    plain_cache = ROOT / "eval" / "cache" / "gemini-3.5-flash-lite.jsonl"
    if plain_cache.exists():
        for line in plain_cache.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                parsed = rec.get("parsed") or {}
                plain[rec["ruling_number"]] = {"codes": parsed.get("codes") or []}

    cases = []
    for r in test:
        a = answers[r["ruling_number"]]
        cases.append({
            "ruling_number": r["ruling_number"],
            "truth": r["hts"],
            "rerank": {"codes": a.get("codes") or []},
            "copilot": copilot[r["ruling_number"]],
            "llm": plain.get(r["ruling_number"], {"codes": []}),
        })

    valid = valid_code_sets(schedule)
    result = {
        "status": "complete",
        "n_cases": 494,
        "provider": provider.name,
        "model": provider.model,
        "prompt_version": PROMPT_VERSION,
        "protocol": (
            "train before 2026-07-01; test on 494 single-code letters dated "
            "2026-07-01..2026-10-09; codes removed from test text"
        ),
        "rerank": tally(cases, "rerank"),
        "copilot": tally(cases, "copilot"),
        "validity_rerank": validity(cases, "rerank", valid),
        "paired_tests_rerank_vs_copilot": paired_against(cases, "rerank", "copilot"),
        "reproduce": f"python eval/run_rerank_eval.py --score-only --provider {provider.name}",
        "output_file": f"outputs/rerank_eval_{provider.name}_{provider.model}.json",
        "scored_on": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    if all(r["ruling_number"] in plain for r in test):
        result["llm"] = tally(cases, "llm")
        result["paired_tests_rerank_vs_llm"] = paired_against(cases, "rerank", "llm")
        result["plain_llm_source"] = "eval/cache/gemini-3.5-flash-lite.jsonl"
    else:
        result["plain_llm_comparison"] = "pending: cached plain-LLM answers for all 494 letters were not found"

    out_path = OUT_DIR / f"rerank_eval_{provider.name}_{provider.model}.json"
    OUT_DIR.mkdir(exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n")
    write_status({
        "status": "complete",
        "n_cases": 494,
        "output_file": str(out_path.relative_to(ROOT)),
        "reproduce": f"python eval/run_rerank_eval.py --score-only --provider {provider.name}",
        "scored_on": result["scored_on"],
    })
    print(json.dumps({k: result[k] for k in ("status", "n_cases", "rerank", "copilot")}, indent=2))
    print(f"Wrote {out_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
