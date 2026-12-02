#!/usr/bin/env python3
"""Parse the downloaded ruling letters into data/processed/rulings_parsed.csv.

Run after scripts/download_rulings.py. Uses the ny*_ids.json indexes for dates and subjects,
and always cites the official CBP URL (https://rulings.cbp.gov/ruling/<number>).
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.data.parse_rulings import parse_corpus  # noqa: E402

COLUMNS = ["ruling_number", "ruling_date", "status", "hts", "hts8", "n_header", "n_holding",
           "origin", "subject", "query", "query_chars", "answer_leaked", "source_url"]


def main(out: Path | None = None) -> None:
    out = out or ROOT / "data" / "processed" / "rulings_parsed.csv"
    meta = []
    for idx in sorted((ROOT / "data/raw/rulings").glob("ny*_ids.json")):
        meta += [{k: v for k, v in r.items() if k != "url"} for r in json.loads(idx.read_text(encoding="utf-8"))]
    rows = parse_corpus(ROOT / "data/raw/rulings/texts", meta)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows):,} rows to {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
