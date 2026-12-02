#!/usr/bin/env python3
"""Extract the HTS product lists behind the extra duties from the official
USITC Chapter 99 text, and write data/extra_duties/scope_lists.csv.

Why: Section 301 (China lists, 2024 review, forced-labor exemptions), Section 232
metals and Section 338 (Canada) apply only to the HTS codes enumerated in the
U.S. notes to Chapter 99, subchapter III. Copying those lists by hand would be
error prone, so this script reads them from the official publication.

How to refresh when USITC publishes a new HTS revision:
    curl -L -o ch99.pdf "https://hts.usitc.gov/reststop/file?release=currentRelease&filename=Chapter%2099"
    pdftotext -layout ch99.pdf ch99.txt          # poppler-utils
    python scripts/build_extra_duty_lists.py ch99.txt
Then review `git diff data/extra_duties/` and re-run the tests.

Each list is cut out of the note text between two markers that quote the official
wording. If a marker is not found, the script stops instead of guessing.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "extra_duties" / "scope_lists.csv"
META = ROOT / "data" / "extra_duties" / "scope_lists_meta.json"

# A table line holds only HTS numbers (4, 6, 8 or 10 digits) separated by spaces.
CODE = r"\d{4}(?:\.\d{2}(?:\.\d{2}(?:\d{2})?)?)?"
TABLE_LINE = re.compile(rf"^\s*{CODE}(?:[\s;,]+{CODE})*[\s;,]*$")
CODE_RE = re.compile(rf"(?<![\d.]){CODE}(?![\d])")
# Codes quoted inside prose always carry dots (e.g. 'provided for in 8517.62.00').
DOTTED_RE = re.compile(r"(?<![\d.])\d{4}\.\d{2}(?:\.\d{2}(?:\d{2})?)?(?![\d])")
PAGE_NOISE = re.compile(r"Harmonized Tariff Schedule|Annotated for Statistical|^\s*XXII\s*$|^\s*99 - [IVX]+ - \d+|U\.S\. Notes")

# (list_id, start marker, end marker, mode, note reference)
# mode 'table' = only lines made of HTS numbers; 'prose' = every dotted HTS number.
LISTS = [
    ("CN301_L1", r"\(b\)\s+Heading 9903\.88\.01 applies", r"\(c\)\s+For the purposes of heading 9903\.88\.02", "table", "U.S. note 20(b), heading 9903.88.01"),
    ("CN301_L2", r"\(d\)\s+Heading 9903\.88\.02 applies", r"\(e\)\s+For the purposes of heading 9903\.88\.03", "table", "U.S. note 20(d), heading 9903.88.02"),
    ("CN301_L3", r"\(f\)\s+Heading 9903\.88\.03 applies", r"\(g\)\s+For the purposes of heading 9903\.88\.04", "table", "U.S. note 20(f), heading 9903.88.03"),
    ("CN301_L3_PARTIAL", r"\(g\)\s+For the purposes of heading 9903\.88\.04", r"\(h\)\s+The U\.S\. Trade Representative determined", "prose", "U.S. note 20(g), heading 9903.88.04 (product descriptions)"),
    ("CN301_L4A", r"\(s\)\s+Heading 9903\.88\.15 applies", r"\(ii\)\s+the following products of China", "table", "U.S. note 20(s)(i), heading 9903.88.15"),
    ("CN301_L4A_PARTIAL", r"\(ii\)\s+the following products of China", r"\(t\)\s+For the purposes of heading 9903\.88\.16", "prose", "U.S. note 20(s)(ii), heading 9903.88.15 (product descriptions)"),
    ("CN301_EXCL", r"^\s*\(vvv\)\s*\(i\)\s+The U\.S\. Trade Representative", r"^\s*\(21\)\(a\)", "prose", "U.S. note 20(vvv)-(www), exclusions 9903.88.69 / 9903.88.70"),
    ("CN301R_9903_91_01", r"\(b\)\s+Heading 9903\.91\.01 applies", r"\(c\)\s+Heading 9903\.91\.02 applies", "prose", "U.S. note 31(b), heading 9903.91.01"),
    ("CN301R_9903_91_02", r"\(c\)\s+Heading 9903\.91\.02 applies", r"\(d\)\s+Heading 9903\.91\.03 applies", "prose", "U.S. note 31(c), heading 9903.91.02"),
    ("CN301R_9903_91_03", r"\(d\)\s+Heading 9903\.91\.03 applies", r"\(e\)\s+Heading 9903\.91\.04 applies", "prose", "U.S. note 31(d), heading 9903.91.03"),
    ("CN301R_9903_91_05", r"\(i\)\s+Heading 9903\.91\.05 applies", r"\(ii\)\s+The additional rate of duty under heading 9903\.91\.05", "prose", "U.S. note 31(f)(i), heading 9903.91.05"),
    ("CN301R_9903_91_06", r"\(g\)\s+Heading 9903\.91\.06 applies", r"\(h\)\s+Heading 9903\.91\.07 applies", "prose", "U.S. note 31(g), heading 9903.91.06"),
    ("CN301R_9903_91_07", r"\(h\)\s+Heading 9903\.91\.07 applies", r"\(i\)\s+Heading 9903\.91\.08 applies", "prose", "U.S. note 31(h), heading 9903.91.07"),
    ("CN301R_9903_91_08", r"\(i\)\s+Heading 9903\.91\.08 applies", r"\(j\)\s+Heading 9903\.91\.11 applies", "prose", "U.S. note 31(i), heading 9903.91.08"),
    ("CN301R_9903_91_11", r"\(j\)\s+Heading 9903\.91\.11 applies", r"\(i\)\s+Heading 9903\.91\.12 applies", "prose", "U.S. note 31(j), heading 9903.91.11"),
    ("S232_METAL_50_AL", r"^\s*\(i\)\s+Articles of aluminum:", r"^\s*\(ii\)\s+Derivative aluminum articles:", "table", "U.S. note 16(c)(i), heading 9903.82.02"),
    ("S232_METAL_50_ALDER", r"^\s*\(ii\)\s+Derivative aluminum articles:", r"^\s*\(iii\)\s+Articles of steel:", "table", "U.S. note 16(c)(ii), heading 9903.82.02"),
    ("S232_METAL_50_ST", r"^\s*\(iii\)\s+Articles of steel:", r"^\s*\(iv\)\s+Derivative steel articles:", "table", "U.S. note 16(c)(iii), heading 9903.82.02"),
    ("S232_METAL_50_STDER", r"^\s*\(iv\)\s+Derivative steel articles:", r"^\s*\(v\)\s+Articles of copper:", "table", "U.S. note 16(c)(iv), heading 9903.82.02"),
    ("S232_METAL_50_CU", r"^\s*\(v\)\s+Articles of copper:", r"^\s*\(vi\)\s+Derivative aluminum articles:", "table", "U.S. note 16(c)(v), heading 9903.82.02"),
    ("S232_METAL_25_ALDER", r"^\s*\(vi\)\s+Derivative aluminum articles:", r"^\s*\(vii\)\s+Derivative steel articles:", "table", "U.S. note 16(c)(vi), heading 9903.82.09"),
    ("S232_METAL_25_STDER", r"^\s*\(vii\)\s+Derivative steel articles:", r"^\s*\(viii\)\s+Articles of copper:", "table", "U.S. note 16(c)(vii), heading 9903.82.09"),
    ("S232_METAL_25_CU", r"^\s*\(viii\)\s+Articles of copper:", r"^\s*\(ix\)\s+Derivative aluminum articles:", "table", "U.S. note 16(c)(viii), heading 9903.82.09"),
    ("S232_METAL_15_ALDER", r"^\s*\(ix\)\s+Derivative aluminum articles:", r"^\s*\(x\)\s+Derivative steel articles:", "table", "U.S. note 16(c)(ix), headings 9903.82.10/.11"),
    ("S232_METAL_15_STDER", r"^\s*\(x\)\s+Derivative steel articles:", r"^\s*\(xi\)\s+Derivative steel articles:", "table", "U.S. note 16(c)(x), headings 9903.82.10/.11"),
    ("S232_METAL_25_XI", r"^\s*\(xi\)\s+Derivative steel articles:", r"^\s*\(d\)\s+Headings 9903\.82\.04 and 9903\.82\.05", "table", "U.S. note 16(c)(xi), heading 9903.82.09"),
    ("FL301_EXEMPT_B", r"\(b\)\s+As provided in heading 9903\.05\.86", r"\(c\)\s+As provided in heading 9903\.05\.87", "table", "U.S. note 52(b), heading 9903.05.86"),
    ("FL301_EXEMPT_C", r"\(c\)\s+As provided in heading 9903\.05\.87", r"\(d\)\s+As provided in heading 9903\.05\.88", "prose", "U.S. note 52(c), heading 9903.05.87"),
    ("FL301_EXEMPT_E", r"\(e\)\s+As provided in heading 9903\.05\.89", r"\(f\)\s+As provided in heading 9903\.05\.90", "table", "U.S. note 52(e), heading 9903.05.89 (pharmaceutical use)"),
    ("CA338_B1", r"\(1\)\s+Heading 9903\.03\.12 applies", r"\(2\)\s+Heading 9903\.03\.13 applies", "table", "U.S. note 51(b)(1), heading 9903.03.12"),
    ("CA338_B2", r"\(2\)\s+Heading 9903\.03\.13 applies", r"\(3\)\s+Heading 9903\.03\.14 applies", "table", "U.S. note 51(b)(2), heading 9903.03.13"),
    ("CA338_B3", r"\(3\)\s+Heading 9903\.03\.14 applies", r"^\s*\(c\)\s", "table", "U.S. note 51(b)(3), heading 9903.03.14"),
    # Other Section 232 programs: only used to raise a 'possible Section 232, check' flag.
    ("S232_AUTOS_FLAG", r"^\s*33\.\s+\(a\)", r"^\s*35\.\s", "prose", "U.S. note 33 (autos and auto parts), headings 9903.94.xx"),
    ("S232_WOOD_FLAG", r"^\s*37\.\s*$", r"^\s*38\.\s*$", "prose", "U.S. note 37 (timber, lumber, wood products), headings 9903.76.xx"),
    ("S232_TRUCKS_FLAG", r"^\s*38\.\s*$", r"^\s*39\.\s*$", "prose", "U.S. note 38 (medium/heavy-duty vehicles and parts), headings 9903.74.xx"),
    ("S232_SEMI_FLAG", r"^\s*39\.\s*$", r"^\s*40\.\s*$", "prose", "U.S. note 39 (semiconductors), heading 9903.79.01"),
    ("S232_PHARMA_FLAG", r"^\s*40\.\s*$", r"^\s*41\.\s*$", "prose", "U.S. note 40 (patented pharmaceuticals), headings 9903.04.60-.70"),
    ("S232_DRONE_FLAG", r"^\s*43\.\s*$", r"^\s*50\.\s*$", "prose", "U.S. note 43 (unmanned aircraft), headings 9903.08.20-.26"),
]


def find(lines: list[str], pattern: str, start: int = 0) -> int:
    rx = re.compile(pattern)
    for i in range(start, len(lines)):
        if rx.search(lines[i]):
            return i
    raise SystemExit(f"Marker not found: {pattern!r}. The note wording changed; update LISTS before trusting the output.")


def extract(lines: list[str], start: str, end: str, mode: str) -> list[str]:
    s = find(lines, start)
    e = find(lines, end, s + 1)
    out: list[str] = []
    for raw in lines[s + 1 if mode == "table" else s:e]:
        if PAGE_NOISE.search(raw):
            continue
        if mode == "table":
            if not TABLE_LINE.match(raw):
                continue
            found = CODE_RE.findall(raw)
        else:
            found = DOTTED_RE.findall(raw)
        for c in found:
            d = re.sub(r"\D", "", c)
            if d.startswith("99") or d.startswith("98"):
                continue  # chapter 98/99 cross-references are not product codes
            if d not in out:
                out.append(d)
    return out


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    src = Path(sys.argv[1])
    text = src.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    m = re.search(r"Harmonized Tariff Schedule of the United States (Revision \d+ \(\d{4}\)|\(\d{4}\)[^\n]*)", text)
    release = m.group(1) if m else "unknown"
    rows = []
    counts = {}
    for list_id, start, end, mode, ref in LISTS:
        codes = extract(lines, start, end, mode)
        if not codes:
            raise SystemExit(f"{list_id}: no codes found; check the markers.")
        counts[list_id] = len(codes)
        for c in codes:
            rows.append({"list_id": list_id, "hts_prefix": c, "note_ref": ref})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["list_id", "hts_prefix", "note_ref"])
        w.writeheader()
        w.writerows(rows)
    META.write_text(json.dumps({
        "source": "USITC HTS Chapter 99 (PDF converted with pdftotext -layout)",
        "source_url": "https://hts.usitc.gov/reststop/file?release=currentRelease&filename=Chapter%2099",
        "release": release,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "counts": counts,
    }, indent=2) + "\n")
    for k, v in counts.items():
        print(f"{k:24s} {v:5d}")
    print(f"Wrote {len(rows)} rows to {OUT.relative_to(ROOT)} from {release}")


if __name__ == "__main__":
    main()
