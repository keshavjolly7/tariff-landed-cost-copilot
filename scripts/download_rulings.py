#!/usr/bin/env python3
"""Download full CBP ruling letters (via the public AMCROSS text export, 200 at a time).

Texts are written to data/raw/rulings/texts/ and are not committed.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDS = ROOT / "data/raw/rulings/ny2026_ids.json"
OUT = ROOT / "data/raw/rulings/texts"
BATCH = 200


def main() -> None:
    ids = [r["rulingNumber"] for r in json.loads(IDS.read_text())]
    OUT.mkdir(parents=True, exist_ok=True)
    have = {p.stem for p in OUT.glob("*.txt")}
    missing = [i for i in ids if i not in have]
    print(f"{len(ids)} listed, {len(have)} already present, {len(missing)} to fetch")
    for start in range(0, len(missing), BATCH):
        chunk = missing[start : start + BATCH]
        dest = ROOT / "data/raw/rulings" / f"batch_{start}.zip"
        url = "https://amcross.us/api/v1/export?format=txt&rulings=" + ",".join(chunk)
        print(f"Fetching {len(chunk)} ({chunk[0]} .. {chunk[-1]})")
        proc = subprocess.run(
            [
                "curl", "-sL", "-m", "180", "--compressed",
                "-A", "TariffLandedCostCopilot/0.1 (portfolio; ruling text refresh)",
                "-o", str(dest), "-w", "%{http_code} %{size_download}",
                url,
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        print(" ", proc.stdout.strip())
        if not dest.exists() or dest.read_bytes()[:2] != b"PK":
            sys.exit(f"Export failed: {dest} {dest.read_bytes()[:200] if dest.exists() else 'missing'}")
        with zipfile.ZipFile(dest) as z:
            z.extractall(OUT)
        dest.unlink()
        time.sleep(2)
    print("texts now", len(list(OUT.glob('*.txt'))))


if __name__ == "__main__":
    main()
