#!/usr/bin/env python3
"""Run the held-out accuracy test and write outputs/accuracy.json."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.classify.evaluate import evaluate_pairs, write_report  # noqa: E402
from src.data.load_pairs import load_pairs  # noqa: E402
from src.tariff.schedule import TariffSchedule  # noqa: E402


def main() -> None:
    pairs = load_pairs()
    schedule = TariffSchedule()
    result = evaluate_pairs(pairs, cutoff="2026-07-01", schedule=schedule, k=15)
    out = ROOT / "outputs/accuracy.json"
    write_report(result, out)
    print(json.dumps(result, indent=2))
    print(f"\nWrote {out}")


if __name__ == "__main__":
    main()
