"""Held-out accuracy tests for HTS suggestion. Only measured numbers are reported.

Protocol (unchanged from Phase 1): train on rulings dated before 2026-07-01, test on the
single-code letters dated 2026-07-01 to 2026-10-09, with every tariff code, heading, chapter
and ruling-number reference removed from the test text.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

from src.classify.hybrid import HybridClassifier, HybridConfig
from src.classify.retrieve import HtsBookBaseline, RulingRetriever
from src.data.parse_rulings import hts8
from src.tariff.schedule import TariffSchedule

# Chosen on the validation window only (train < 2026-01-01, validate 2026-01-01..2026-06-30).
FINAL_CONFIG = HybridConfig(k=25, power=2.0, lam=0.8, lam10=0.0)
CUTOFF = "2026-07-01"


def time_split(rows: list[dict], cutoff: str = CUTOFF) -> tuple[list[dict], list[dict]]:
    return [r for r in rows if r.get("ruling_date", "") < cutoff], [r for r in rows if r.get("ruling_date", "") >= cutoff]


def usable(rows: list[dict], statuses=("clean_single", "clean_primary")) -> list[dict]:
    return [r for r in rows if r.get("status") in statuses and r.get("query") and r.get("hts") and not r.get("answer_leaked")]


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - m) / d, (c + m) / d)


def _hit8(truth: str, codes: list[str]) -> bool:
    t = hts8(truth)
    return bool(t) and t in {hts8(c) or c for c in codes}


def _tally(test: list[dict], predict) -> dict:
    """predict(row) -> (codes10, codes8) ranked best-first."""
    c = Counter()
    for r in test:
        s10, s8 = predict(r)
        c["t1_10"] += r["hts"] in s10[:1]
        c["t3_10"] += r["hts"] in s10[:3]
        c["t1_8"] += _hit8(r["hts"], s8[:1])
        c["t3_8"] += _hit8(r["hts"], s8[:3])
    n = len(test)
    out = {"n": n}
    for key in ("t1_8", "t3_8", "t1_10", "t3_10"):
        lo, hi = wilson(c[key], n)
        out[key.replace("t", "top", 1)] = round(c[key] / n, 4) if n else 0.0
        out[key.replace("t", "top", 1) + "_correct"] = c[key]
        out[key.replace("t", "top", 1) + "_ci95"] = [round(lo, 4), round(hi, 4)]
    return out


def _phase1_predictor(train: list[dict]):
    m = RulingRetriever(k_neighbors=15).fit(train)

    def predict(r):
        p = m.suggest(r["query"], top_n=3, k=15)
        s10 = [s["hts"] for s in p["suggestions"]]
        s8 = [s["hts8"] for s in p.get("suggestions_8digit", [])]
        return s10, s8
    return predict


def _hybrid_predictor(train: list[dict], catalog, cfg: HybridConfig = FINAL_CONFIG):
    m = HybridClassifier(cfg, catalog).fit(train)

    def predict(r):
        p = m.suggest(r["query"], top_n=3, explain=False)
        return [s["hts"] for s in p["suggestions"]], [s["hts"] for s in p["suggestions_8digit"]]
    return predict, m


def calibration(model: HybridClassifier, test: list[dict], bins=(0.0, 0.3, 0.5, 0.7, 1.01)) -> list[dict]:
    rows = []
    for r in test:
        p = model.suggest(r["query"], top_n=3, explain=False)
        c8 = p["suggestions_8digit"][0]
        rows.append((c8["confidence"], _hit8(r["hts"], [c8["hts"]])))
    out = []
    for lo, hi in zip(bins[:-1], bins[1:]):
        grp = [ok for conf, ok in rows if lo <= conf < hi]
        out.append({"confidence_range": f"{lo:.0%} to {min(hi, 1.0):.0%}", "n": len(grp),
                    "top1_correct": int(sum(grp)), "top1": round(sum(grp) / len(grp), 4) if grp else None})
    return out


def run_all(pairs: list[dict], schedule: TariffSchedule) -> dict:
    ok = usable(pairs)
    strict = [r for r in ok if r["status"] == "clean_single"]
    catalog = schedule.article_catalog(8)

    # ---- main protocol: same 494 letters as Phase 1 --------------------
    train_all = [r for r in ok if r["ruling_date"] < CUTOFF]
    train_2026 = [r for r in strict if "2026-01-01" <= r["ruling_date"] < CUTOFF]   # what Phase 1 trained on
    test = [r for r in strict if r["ruling_date"] >= CUTOFF]

    methods = {}
    methods["phase1_method_2026_train"] = _tally(test, _phase1_predictor(train_2026))
    methods["phase1_method_all_years_train"] = _tally(test, _phase1_predictor(train_all))
    pred, _ = _hybrid_predictor(train_2026, catalog)
    methods["hybrid_2026_train"] = _tally(test, pred)
    pred, model = _hybrid_predictor(train_all, catalog)
    methods["hybrid_all_years_train"] = _tally(test, pred)
    book = HtsBookBaseline(catalog)
    methods["baseline_hts_article_text"] = _tally(
        test, lambda r: ([s["hts"] for s in book.suggest(r["query"], 3)["suggestions"]],
                         [s["hts8"] for s in book.suggest(r["query"], 3)["suggestions"]]))
    maj10 = [c for c, _ in Counter(r["hts"] for r in train_all).most_common(3)]
    maj8 = [c for c, _ in Counter(hts8(r["hts"]) for r in train_all).most_common(3)]
    methods["baseline_most_common_code"] = _tally(test, lambda r: (maj10, maj8))
    calib = calibration(model, test)

    # ---- second split, not used for tuning: train before 2025, test all clean 2025 letters ----
    tr25 = [r for r in ok if r["ruling_date"] < "2025-01-01"]
    te25 = [r for r in ok if "2025-01-01" <= r["ruling_date"] < "2026-01-01"]
    pred25, model25 = _hybrid_predictor(tr25, catalog)
    split2025 = {
        "calibration_8digit_top1": calibration(model25, te25),
        "n_train": len(tr25), "n_test": len(te25),
        "hybrid": _tally(te25, pred25),
        "phase1_method": _tally(te25, _phase1_predictor(tr25)),
    }

    years = Counter(r["ruling_date"][:4] for r in ok)
    return {
        "protocol": "train before 2026-07-01; test on single-code letters dated 2026-07-01..2026-10-09; codes, headings, chapters and ruling numbers removed from test text",
        "final_config": FINAL_CONFIG.label(),
        "n_train_all_years": len(train_all), "n_train_2026_only": len(train_2026), "n_test": len(test),
        "train_date_range": [min(r["ruling_date"] for r in train_all), max(r["ruling_date"] for r in train_all)],
        "test_date_range": [min(r["ruling_date"] for r in test), max(r["ruling_date"] for r in test)],
        "methods": methods,
        "calibration_8digit_top1": calib,
        "split_train_before_2025_test_2025": split2025,
        "clean_letters_by_year": dict(sorted(years.items())),
    }


def write_report(result: dict, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n")
