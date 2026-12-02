#!/usr/bin/env python3
"""Re-download the current official USITC HTS export and update the manifest."""
from __future__ import annotations

import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "data/raw/hts/htsdata.csv"
MANIFEST = ROOT / "data/raw/hts/manifest.json"
RELEASE_URL = "https://hts.usitc.gov/reststop/releaseList"
EXPORT_URL = "https://hts.usitc.gov/reststop/exportList?from=0100&to=9999&format=CSV&styles=false"


def main() -> None:
    with urllib.request.urlopen(RELEASE_URL, timeout=60) as resp:
        releases = json.loads(resp.read().decode())
    current = next((r for r in releases if str(r.get("status", "")).lower() == "current"), None)
    if not current:
        sys.exit("No current HTS release found.")
    print("Current:", current.get("name"), current.get("title"), current.get("releaseStartDate"))
    req = urllib.request.Request(EXPORT_URL, headers={"User-Agent": "TariffLandedCostCopilot/0.1 refresh"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = resp.read()
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    CSV_PATH.write_bytes(data)
    # publication date is MM/DD/YYYY on the release list
    pub = current.get("date") or ""
    eff = current.get("releaseStartDate") or current.get("target") or ""
    def iso(mmddyyyy: str) -> str:
        if not mmddyyyy or "/" not in mmddyyyy:
            return mmddyyyy
        m, d, y = mmddyyyy.split("/")
        return f"{y.zfill(4)}-{m.zfill(2)}-{d.zfill(2)}"
    manifest = {
        "source": "USITC HTS REST export",
        "url": EXPORT_URL,
        "release_id": current.get("name"),
        "release_title": current.get("description") or current.get("title"),
        "effective_date": iso(eff),
        "publication_date": iso(pub),
        "source_checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "bytes": len(data),
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    print("Wrote", CSV_PATH, "bytes", len(data))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
