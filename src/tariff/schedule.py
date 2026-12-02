"""Load the official USITC Harmonized Tariff Schedule export and look up rates.

10-digit statistical lines often have a blank rate and inherit the 8-digit
parent's rate. Narrative ("see note") rates are not silently converted to a
percent; they come back as needs_review.
"""
from __future__ import annotations

import csv
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CSV = ROOT / "data" / "raw" / "hts" / "htsdata.csv"
DEFAULT_MANIFEST = ROOT / "data" / "raw" / "hts" / "manifest.json"

PROGRAM_SPLIT = re.compile(r"\s*,\s*")
# A rate token plus an optional program list in parentheses.
CHUNK_RE = re.compile(
    r"(?P<rate>Free|No change|See [0-9][0-9.]+(?:\s*-\s*[0-9][0-9.]+)?|"
    r"The duty[^.]*?|The rate[^.]*?|"
    r"\$[0-9.]+/[A-Za-z.]+(?:\s*\+\s*[0-9.]+%)?|"
    r"[0-9.]+¢/[A-Za-z.]+(?:\s*\+\s*[0-9.]+%)?|"
    r"[0-9.]+¢\s*(?:each|head|kg)?|"
    r"[0-9.]+%(?:\s+on the entire set)?)"
    r"(?:\s*\((?P<programs>[^)]*)\))?",
    re.I,
)
AD_VALOREM_RE = re.compile(r"^(\d+(?:\.\d+)?)%$")
# 1¢/kg  0.9¢ each  68¢/head  $1.104/kg  14.27¢/ liter
SPECIFIC_RE = re.compile(
    r"^(?P<cur>\$)?(?P<amt>\d+(?:\.\d+)?)(?P<cent>¢)?\s*(?:/|\s+)(?P<unit>[A-Za-z.]+)$"
    r"|^(?P<amt2>\d+(?:\.\d+)?)¢\s*(?P<unit2>each|head)$"
)
COMPOUND_RE = re.compile(
    r"^(?P<cur>\$)?(?P<amt>\d+(?:\.\d+)?)(?P<cent>¢)?\s*/\s*(?P<unit>[A-Za-z.]+)"
    r"\s*\+\s*(?P<pct>\d+(?:\.\d+)?)%$"
)


def digits(code: str) -> str:
    return re.sub(r"\D", "", code or "")


def format_hts(code: str) -> str:
    d = digits(code)
    if len(d) >= 10:
        return f"{d[:4]}.{d[4:6]}.{d[6:8]}.{d[8:10]}"
    if len(d) == 8:
        return f"{d[:4]}.{d[4:6]}.{d[6:8]}"
    if len(d) == 6:
        return f"{d[:4]}.{d[4:6]}"
    if len(d) == 4:
        return d
    return (code or "").strip()


@dataclass
class ParsedRate:
    kind: str  # free, ad_valorem, specific, compound, no_change, needs_review, blank
    raw: str
    ad_valorem: float | None = None  # 0.068 for 6.8%
    amount: float | None = None      # dollars per unit
    unit: str | None = None
    reason: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _to_dollars(amount: float, in_cents: bool) -> float:
    return amount / 100.0 if in_cents else amount


def parse_rate_text(raw: str) -> ParsedRate:
    s = re.sub(r"\s+", " ", (raw or "").strip())
    if not s:
        return ParsedRate(kind="blank", raw=s, reason="No rate printed on this line.")
    if s.lower() == "free":
        return ParsedRate(kind="free", raw=s, ad_valorem=0.0, amount=0.0)
    if s.lower() == "no change":
        return ParsedRate(kind="no_change", raw=s, reason="Special column says 'No change'; use the general rate.")
    m = AD_VALOREM_RE.fullmatch(s)
    if m:
        return ParsedRate(kind="ad_valorem", raw=s, ad_valorem=float(m.group(1)) / 100.0)
    m = COMPOUND_RE.fullmatch(s)
    if m:
        cents = bool(m.group("cent"))
        return ParsedRate(
            kind="compound",
            raw=s,
            ad_valorem=float(m.group("pct")) / 100.0,
            amount=_to_dollars(float(m.group("amt")), cents),
            unit=m.group("unit").lower().strip("."),
        )
    m = SPECIFIC_RE.fullmatch(s)
    if m:
        if m.group("amt2") is not None:
            return ParsedRate(
                kind="specific",
                raw=s,
                amount=_to_dollars(float(m.group("amt2")), True),
                unit=m.group("unit2").lower(),
            )
        cents = bool(m.group("cent"))
        dollars = m.group("cur") == "$"
        return ParsedRate(
            kind="specific",
            raw=s,
            amount=_to_dollars(float(m.group("amt")), cents and not dollars),
            unit=(m.group("unit") or "").lower().strip("."),
        )
    return ParsedRate(kind="needs_review", raw=s, reason="Rate is narrative or not a simple Free / percent / per-unit amount.")


def _programs(text: str) -> list[str]:
    parts = [p.strip() for p in PROGRAM_SPLIT.split(text or "") if p.strip()]
    return parts


def has_program(programs: list[str], symbol: str) -> bool:
    """Match S without matching S+, and A without matching A+."""
    symbol = symbol.strip()
    for p in programs:
        if p == symbol:
            return True
    return False


@dataclass
class LineRate:
    parsed: ParsedRate
    raw: str
    programs: list[str] = field(default_factory=list)
    inherited_from: str | None = None


@dataclass
class TariffLine:
    hts: str
    hts_digits: str
    indent: int
    description: str
    description_path: str
    unit_of_quantity: str
    general_raw: str
    special_raw: str
    column2_raw: str
    additional_duties_raw: str
    general: ParsedRate = field(default_factory=lambda: ParsedRate("blank", ""))
    inherited_from: str | None = None


class TariffSchedule:
    def __init__(self, csv_path: str | Path = DEFAULT_CSV, manifest_path: str | Path = DEFAULT_MANIFEST):
        self.csv_path = Path(csv_path)
        self.manifest_path = Path(manifest_path)
        self.manifest = {}
        if self.manifest_path.exists():
            self.manifest = json.loads(self.manifest_path.read_text())
        self.rows: list[TariffLine] = []
        self.by_digits: dict[str, TariffLine] = {}
        self.loaded_at = datetime.now().astimezone()
        self._load()

    @property
    def release_id(self) -> str:
        return self.manifest.get("release_id", "unknown")

    @property
    def release_title(self) -> str:
        return self.manifest.get("release_title", "USITC HTS")

    @property
    def effective_date(self) -> str:
        return self.manifest.get("effective_date", "")

    @property
    def refreshed_at(self) -> str:
        return self.manifest.get("source_checked_at") or self.loaded_at.isoformat(timespec="seconds")

    def _load(self) -> None:
        path_stack: list[tuple[int, str]] = []
        with self.csv_path.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for rec in reader:
                num = (rec.get("HTS Number") or "").strip()
                try:
                    indent = int((rec.get("Indent") or "0").strip() or 0)
                except ValueError:
                    indent = 0
                desc = (rec.get("Description") or "").strip()
                while path_stack and path_stack[-1][0] >= indent:
                    path_stack.pop()
                if desc:
                    path_stack.append((indent, desc))
                path = " ".join(d for _, d in path_stack)
                d = digits(num)
                line = TariffLine(
                    hts=num,
                    hts_digits=d,
                    indent=indent,
                    description=desc,
                    description_path=path,
                    unit_of_quantity=(rec.get("Unit of Quantity") or "").strip(),
                    general_raw=(rec.get("General Rate of Duty") or "").strip(),
                    special_raw=(rec.get("Special Rate of Duty") or "").strip(),
                    column2_raw=(rec.get("Column 2 Rate of Duty") or "").strip(),
                    additional_duties_raw=(rec.get("Additional Duties") or "").strip(),
                )
                line.general = parse_rate_text(line.general_raw)
                self.rows.append(line)
                if d:
                    self.by_digits[d] = line
        # inherit general rates from 8-digit (then 10-digit's own if present)
        for line in self.rows:
            if line.general.kind != "blank" or len(line.hts_digits) < 8:
                continue
            parent = self.by_digits.get(line.hts_digits[:8])
            if parent and parent.general.kind != "blank":
                line.general = parent.general
                line.inherited_from = parent.hts or format_hts(parent.hts_digits)
                if not line.general_raw:
                    line.general_raw = parent.general_raw
                if not line.special_raw:
                    line.special_raw = parent.special_raw
                if not line.column2_raw:
                    line.column2_raw = parent.column2_raw

    def get(self, code: str) -> TariffLine | None:
        d = digits(code)
        if not d:
            return None
        if d in self.by_digits:
            return self.by_digits[d]
        if len(d) >= 10 and d[:10] in self.by_digits:
            return self.by_digits[d[:10]]
        if len(d) >= 8 and d[:8] in self.by_digits:
            return self.by_digits[d[:8]]
        return None

    def usmca_special(self, code: str) -> tuple[ParsedRate, str, str]:
        """Return (rate, raw_chunk, note). Prefer symbol S, never guess S+."""
        line = self.get(code)
        if line is None:
            return ParsedRate("needs_review", "", reason="HTS code not found in the loaded schedule."), "", "not_found"
        special = line.special_raw
        if not special:
            # try 8-digit parent special
            parent = self.by_digits.get(digits(code)[:8]) if len(digits(code)) >= 8 else None
            special = (parent.special_raw if parent else "") or ""
        if not special:
            return line.general, line.general_raw, "no_special_column"
        if re.fullmatch(r"No change", special, re.I):
            return line.general, line.general_raw, "no_change"
        # Prefer an explicit S (not S+) chunk.
        s_chunk = None
        splus_only = False
        for m in CHUNK_RE.finditer(special):
            programs = _programs(m.group("programs") or "")
            if has_program(programs, "S"):
                s_chunk = m
                break
            if has_program(programs, "S+"):
                splus_only = True
        if s_chunk:
            raw_rate = s_chunk.group("rate").strip()
            parsed = parse_rate_text(raw_rate)
            if parsed.kind == "no_change":
                return line.general, line.general_raw, "s_no_change"
            return parsed, s_chunk.group(0).strip(), "usmca_s"
        if splus_only:
            return ParsedRate(
                kind="needs_review",
                raw=special,
                reason="This line uses USMCA symbol S+, which can differ by country or quota. Not guessed.",
            ), special, "usmca_splus"
        return line.general, line.general_raw, "no_usmca_s"

    def lookup(self, code: str) -> dict:
        line = self.get(code)
        if line is None:
            return {
                "found": False,
                "hts_query": code,
                "reason": "HTS code not found in the loaded USITC schedule.",
                "schedule": self.provenance(),
            }
        usmca_rate, usmca_raw, usmca_note = self.usmca_special(code)
        return {
            "found": True,
            "hts": line.hts or format_hts(line.hts_digits),
            "hts_query": code,
            "description": line.description,
            "description_path": line.description_path,
            "unit_of_quantity": line.unit_of_quantity,
            "general_raw": line.general_raw,
            "general": line.general.to_dict(),
            "special_raw": line.special_raw,
            "column2_raw": line.column2_raw,
            "inherited_from": line.inherited_from,
            "usmca": usmca_rate.to_dict(),
            "usmca_raw": usmca_raw,
            "usmca_note": usmca_note,
            "schedule": self.provenance(),
        }

    def provenance(self) -> dict:
        return {
            "source": "U.S. International Trade Commission, Harmonized Tariff Schedule",
            "release_id": self.release_id,
            "release_title": self.release_title,
            "effective_date": self.effective_date,
            "refreshed_at": self.refreshed_at,
            "file": str(self.csv_path.name),
            "disclaimer": (
                "Base Column 1 / Special rates only. Section 301, Section 232, "
                "IEEPA/reciprocal tariffs, and AD/CVD are not included in Phase 1."
            ),
        }

    def article_catalog(self, min_digits: int = 8) -> list[tuple[str, str]]:
        """(hts, searchable description) for the book-lookup baseline."""
        out = []
        seen = set()
        for line in self.rows:
            if len(line.hts_digits) < min_digits:
                continue
            # Prefer 10-digit if present; also index 8-digit legal lines with a rate.
            if len(line.hts_digits) not in (8, 10):
                continue
            key = line.hts_digits
            if key in seen:
                continue
            seen.add(key)
            text = line.description_path or line.description
            if text:
                out.append((line.hts or format_hts(key), text))
        return out
