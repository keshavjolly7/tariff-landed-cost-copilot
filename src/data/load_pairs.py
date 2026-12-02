"""Load the processed description -> HTS table used by the app and the accuracy test."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CSV = ROOT / "data" / "processed" / "rulings_parsed.csv"


def _truthy(v) -> bool:
    return str(v).strip().lower() in {"1", "true", "t", "yes"}


def load_pairs(path: str | Path = DEFAULT_CSV, clean_only: bool = False) -> list[dict]:
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))   # long letters; also safe on Windows
    path = Path(path)
    with path.open(encoding="utf-8", newline="") as f:
        rows = []
        for rec in csv.DictReader(f):
            rec["answer_leaked"] = _truthy(rec.get("answer_leaked"))
            rec["query_chars"] = int(rec.get("query_chars") or 0)
            rec["n_header"] = int(rec.get("n_header") or 0)
            rec["n_holding"] = int(rec.get("n_holding") or 0)
            if clean_only:
                if rec.get("status") != "clean_single" or not rec.get("query") or rec["answer_leaked"]:
                    continue
            rows.append(rec)
        return rows
