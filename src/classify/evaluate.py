"""Held-out accuracy test for HTS suggestion. Reports only measured numbers."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from src.classify.retrieve import HtsBookBaseline, RulingRetriever
from src.data.parse_rulings import hts8
from src.tariff.schedule import TariffSchedule

ROOT = Path(__file__).resolve().parents[2]


def time_split(rows: list[dict], cutoff: str = "2026-07-01") -> tuple[list[dict], list[dict]]:
    train = [r for r in rows if r.get("ruling_date", "") < cutoff]
    test = [r for r in rows if r.get("ruling_date", "") >= cutoff]
    return train, test


def _hit(truth: str, suggestions: list[str], level: str) -> bool:
    if level == "8":
        t = hts8(truth)
        return t in {hts8(s) or s for s in suggestions} if t else False
    return truth in suggestions


def score_split(train: list[dict], test: list[dict], schedule: TariffSchedule | None = None, k: int = 15) -> dict:
    retriever = RulingRetriever(k_neighbors=k).fit(train)
    book = None
    if schedule is not None:
        book = HtsBookBaseline(schedule.article_catalog(min_digits=8))

    majority = Counter(r["hts"] for r in train).most_common(3)
    majority_codes = [c for c, _ in majority]
    majority8 = [c for c, _ in Counter(r["hts8"] for r in train).most_common(3)]

    def blank():
        return {"top1": 0, "top3": 0, "n": 0}

    stats = {
        "retriever_10": blank(),
        "retriever_8": blank(),
        "book_10": blank(),
        "book_8": blank(),
        "majority_10": blank(),
        "majority_8": blank(),
    }

    for row in test:
        truth = row["hts"]
        pred = retriever.suggest(row["query"], top_n=3, k=k)
        codes10 = [s["hts"] for s in pred.get("suggestions", [])]
        # 8-digit ranking uses the 8-digit vote list when present
        codes8 = [s["hts8"] for s in pred.get("suggestions_8digit", [])] or [hts8(c) for c in codes10]
        _accumulate(stats["retriever_10"], truth, codes10, "10")
        _accumulate(stats["retriever_8"], truth, codes8, "8")
        _accumulate(stats["majority_10"], truth, majority_codes, "10")
        _accumulate(stats["majority_8"], truth, majority8, "8")
        if book is not None:
            b = book.suggest(row["query"], top_n=3)
            b10 = [s["hts"] for s in b.get("suggestions", [])]
            b8 = [s["hts8"] for s in b.get("suggestions", [])]
            _accumulate(stats["book_10"], truth, b10, "10")
            _accumulate(stats["book_8"], truth, b8, "8")

    out_stats = {name: _finalize(v) for name, v in stats.items()}
    return {
        "cutoff": None,
        "n_train": len(train),
        "n_test": len(test),
        "k_neighbors": k,
        "metrics": out_stats,
        "majority_codes": majority_codes,
    }


def _accumulate(bucket: dict, truth: str, suggestions: list[str], level: str) -> None:
    bucket["n"] += 1
    if not suggestions:
        return
    if _hit(truth, suggestions[:1], level):
        bucket["top1"] += 1
    if _hit(truth, suggestions[:3], level):
        bucket["top3"] += 1


def _finalize(bucket: dict) -> dict:
    n = bucket["n"] or 1
    return {
        "n": bucket["n"],
        "top1_correct": bucket["top1"],
        "top3_correct": bucket["top3"],
        "top1": round(bucket["top1"] / n, 4),
        "top3": round(bucket["top3"] / n, 4),
    }


def evaluate_pairs(pairs: list[dict], cutoff: str = "2026-07-01", schedule: TariffSchedule | None = None, k: int = 15) -> dict:
    usable = [
        r for r in pairs
        if r.get("status") == "clean_single" and r.get("query") and r.get("hts") and not r.get("answer_leaked")
    ]
    # CSV may store answer_leaked as string
    usable = [
        r for r in usable
        if str(r.get("answer_leaked", "False")) in {"False", "false", "0", ""}
    ]
    train, test = time_split(usable, cutoff)
    result = score_split(train, test, schedule=schedule, k=k)
    result["cutoff"] = cutoff
    result["n_clean"] = len(usable)
    result["train_date_min"] = min((r["ruling_date"] for r in train), default="")
    result["train_date_max"] = max((r["ruling_date"] for r in train), default="")
    result["test_date_min"] = min((r["ruling_date"] for r in test), default="")
    result["test_date_max"] = max((r["ruling_date"] for r in test), default="")
    return result


def write_report(result: dict, path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2) + "\n")
