#!/usr/bin/env python3
"""Download full CBP ruling letters (via the public AMCROSS text export, 200 at a time).

Reads every data/raw/rulings/ny*_ids.json index, writes letters to data/raw/rulings/texts/
(not committed), skips letters already present, and pauses between requests.
Uses only the Python standard library so it also runs on Windows.
"""
from __future__ import annotations

import io
import json
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data/raw/rulings"
OUT = RAW / "texts"
BATCH = 200
PAUSE_SECONDS = 2.5


def main() -> None:
    ids: list[str] = []
    for idx in sorted(RAW.glob("ny*_ids.json")):
        ids += [r["rulingNumber"] for r in json.loads(idx.read_text())]
    OUT.mkdir(parents=True, exist_ok=True)
    have = {p.stem for p in OUT.glob("*.txt")}
    missing = [i for i in dict.fromkeys(ids) if i not in have]
    print(f"{len(set(ids))} listed, {len(have)} present, {len(missing)} to fetch", flush=True)
    for start in range(0, len(missing), BATCH):
        chunk = missing[start : start + BATCH]
        url = "https://amcross.us/api/v1/export?format=txt&rulings=" + ",".join(chunk)
        req = urllib.request.Request(url, headers={"User-Agent": "TariffLandedCostCopilot/0.1 (portfolio; ruling text refresh)"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=180) as resp:
                    data = resp.read()
                break
            except Exception as exc:  # network hiccup: wait and retry
                print("  retry", attempt + 1, exc, flush=True)
                time.sleep(10)
        else:
            sys.exit("Download failed after 3 tries; re-run to resume.")
        if data[:2] != b"PK":
            sys.exit(f"Not a zip response: {data[:200]!r}")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(OUT)
        print(f"  fetched {start + len(chunk)} / {len(missing)}", flush=True)
        time.sleep(PAUSE_SECONDS)
    print("texts now", len(list(OUT.glob("*.txt"))), flush=True)


if __name__ == "__main__":
    main()
