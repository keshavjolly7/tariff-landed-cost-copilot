"""Extra U.S. import duties that sit on top of the HTS base rate.

All rates, headings, dates and sources come from data/extra_duties/extra_duties.csv
(one row per rule). The HTS product lists behind each rule come from
data/extra_duties/scope_lists.csv, which scripts/build_extra_duty_lists.py extracts
from the official USITC Chapter 99 text. Nothing here is a hard-coded rate.

Each returned line has a status:
  applies       - the rule covers this HTS code and origin; its amount is added
  needs_review  - it may apply, but it depends on facts the app cannot see
                  (metal weight, end use, a product description). Shown, never added.
  not_charged   - the rule exists but an official exemption switches it off here
  info          - context such as tariffs that are no longer collected
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from src.tariff.schedule import digits

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data" / "extra_duties"

METAL_CHAPTERS = {"72", "73", "74", "76"}
SUPPORTED = ("CN", "MX", "CA", "IN", "VN")


@dataclass
class Rule:
    rule_id: str
    kind: str
    country: str
    program: str
    label: str
    heading: str
    rate_pct: str
    rate_basis: str
    scope: str
    scope_lists: list[str]
    effective_date: str
    end_date: str
    status: str
    exemptions: str
    stacking: str
    source_name: str
    source_url: str
    checked_on: str
    notes: str

    @property
    def rate(self) -> float | None:
        try:
            return float(self.rate_pct) / 100.0
        except (TypeError, ValueError):
            return None

    def active_on(self, day: date) -> bool:
        if self.effective_date and date.fromisoformat(self.effective_date) > day:
            return False
        if self.end_date and date.fromisoformat(self.end_date) <= day:
            return False
        return True


def _pct_text(rule: Rule) -> str:
    if rule.rate_basis == "total_cap":
        return f"{rule.rate_pct}% combined"
    if not rule.rate_pct:
        return ""
    return f"{rule.rate_pct}%"


class ExtraDuties:
    def __init__(self, data_dir: str | Path = DATA_DIR):
        self.data_dir = Path(data_dir)
        self.manifest = json.loads((self.data_dir / "manifest.json").read_text(encoding="utf-8"))
        self.as_of = self.manifest["as_of"]
        self.rules: list[Rule] = []
        with (self.data_dir / self.manifest["rules_file"]).open(encoding="utf-8", newline="") as f:
            for rec in csv.DictReader(f):
                rec["scope_lists"] = [s for s in (rec.get("scope_lists") or "").split(";") if s]
                self.rules.append(Rule(**rec))
        self.lists: dict[str, list[str]] = defaultdict(list)
        for name in (self.manifest["lists_file"], self.manifest.get("manual_lists_file")):
            if not name:
                continue
            with (self.data_dir / name).open(encoding="utf-8", newline="") as f:
                for rec in csv.DictReader(f):
                    self.lists[rec["list_id"]].append(rec["hts_prefix"])
        self._validate()

    # ------------------------------------------------------------------ checks
    def _validate(self) -> None:
        """Refuse to run on a broken table instead of silently under-charging."""
        ids = set()
        for r in self.rules:
            if r.rule_id in ids:
                raise ValueError(f"Duplicate rule_id {r.rule_id}")
            ids.add(r.rule_id)
            if r.country not in SUPPORTED + ("ALL",):
                raise ValueError(f"{r.rule_id}: unknown country {r.country}")
            if r.status in {"in_force"} and r.rate_basis in {"additional", "total_cap"} and r.rate is None:
                raise ValueError(f"{r.rule_id}: in-force rule without a numeric rate")
            if not r.source_url.startswith("https://"):
                raise ValueError(f"{r.rule_id}: every rule needs an official source URL")
            for lst in r.scope_lists:
                if not self.lists.get(lst):
                    raise ValueError(f"{r.rule_id}: scope list {lst} is empty or missing")

    def provenance(self) -> dict:
        return {
            "as_of": self.as_of,
            "version": self.manifest.get("version"),
            "hts_release": self.manifest.get("hts_release"),
            "file": f"data/extra_duties/{self.manifest['rules_file']}",
        }

    # ----------------------------------------------------------------- helpers
    def _match(self, code: str, list_ids: list[str]) -> str | None:
        """'full' when the code sits inside a listed provision, 'partial' when only
        some longer statistical lines under the code are listed."""
        best = None
        for lid in list_ids:
            for p in self.lists.get(lid, ()):
                if code.startswith(p):
                    return "full"
                if p.startswith(code):
                    best = "partial"
        return best

    def _rules(self, country: str, kind: str, day: date) -> list[Rule]:
        return [
            r for r in self.rules
            if r.kind == kind and r.country in (country, "ALL") and (r.status in {"upcoming"} or r.active_on(day))
        ]

    @staticmethod
    def _line(rule: Rule, status: str, reason: str, rate: float | None = None) -> dict:
        return {
            "rule_id": rule.rule_id,
            "program": rule.program,
            "label": rule.label,
            "heading": rule.heading,
            "rate_pct": rule.rate_pct,
            "rate": rate if rate is not None else rule.rate,
            "rate_text": _pct_text(rule),
            "rate_basis": rule.rate_basis,
            "status": status,
            "reason": reason,
            "effective_date": rule.effective_date,
            "end_date": rule.end_date,
            "stacking": rule.stacking,
            "source_name": rule.source_name,
            "source_url": rule.source_url,
        }

    # ------------------------------------------------------------------ lookup
    def lookup(self, hts: str, country: str, usmca_free: bool = False, as_of: str | None = None) -> dict:
        """Extra duty lines for one HTS code and origin.

        usmca_free: True when the goods are assumed to qualify for USMCA and the
        USMCA (or general) rate is Free. Only meaningful for MX and CA.
        """
        if country not in SUPPORTED:
            raise ValueError(f"Unsupported origin {country}. Supported: {', '.join(SUPPORTED)}.")
        day = date.fromisoformat(as_of or self.as_of)
        code = digits(hts)[:10]
        lines: list[dict] = []
        info: list[dict] = []
        if len(code) < 6:
            return {
                "hts": hts, "country": country, "as_of": day.isoformat(), "lines": [], "info": [],
                "coverage": "needs_review",
                "coverage_reason": "The HTS code is too short to check the extra-duty lists.",
            }
        chapter = code[:2]

        # 1. Section 232 metals (all countries).
        metal_applies = False
        metal_possible = False
        for r in self._rules(country, "s232_metal", day):
            m = self._match(code, r.scope_lists)
            if not m:
                continue
            if m == "partial":
                lines.append(self._line(r, "needs_review", "Only some 10-digit lines under this code are on the Section 232 list."))
                metal_possible = True
            elif chapter in METAL_CHAPTERS:
                lines.append(self._line(r, "applies", f"Listed in {r.source_name.split(' and ')[-1]}; chapter {chapter} goods are covered regardless of metal weight."))
                metal_applies = True
            else:
                lines.append(self._line(r, "needs_review", "Listed, but outside chapters 72-76 it applies only if steel, aluminum or copper is at least 15% of the article's weight."))
                metal_possible = True

        # 2. Other Section 232 programs: flag only.
        other_232 = False
        for r in self._rules(country, "s232_flag", day):
            if self._match(code, r.scope_lists):
                if r.status == "upcoming" and not r.active_on(day):
                    info.append(self._line(r, "info", f"Announced, starts {r.effective_date}. {r.notes}"))
                    continue
                lines.append(self._line(r, "needs_review", r.notes))
                other_232 = True

        # 3. China Section 301 (lists and 2024 review).
        if country == "CN":
            review = None
            for r in self._rules(country, "cn301_review", day):
                if self._match(code, r.scope_lists) == "full":
                    review = r
                    break
            list_hit = None
            list_partial = []
            for r in self._rules(country, "cn301_list", day):
                m = self._match(code, r.scope_lists)
                if m == "full" and r.status == "in_force" and list_hit is None:
                    list_hit = r
                elif m:
                    list_partial.append(r)
            if review:
                reason = "On the 2024 four-year-review list (U.S. note 31)."
                if list_hit:
                    reason += f" It replaces the {list_hit.label} rate of {list_hit.rate_pct}%."
                lines.append(self._line(review, "applies", reason))
            elif list_hit:
                lines.append(self._line(list_hit, "applies", f"Listed in {list_hit.source_name.split(';')[0]}."))
            for r in list_partial:
                if review or list_hit:
                    continue
                lines.append(self._line(r, "needs_review", r.notes or "Only some products under this code are covered; check the note."))
            if not (review or list_hit or list_partial):
                info.append({"label": "Section 301 China lists 1-4A", "status": "info",
                             "reason": "Checked: this code is not on lists 1, 2, 3 or 4A or the 2024 review lists."})
            for r in self._rules(country, "cn301_exclusion", day):
                if (review or list_hit) and self._match(code, r.scope_lists):
                    lines.append(self._line(r, "needs_review", "An active USTR exclusion names this code for some products. If it covers your exact product, the list duty above is not charged."))

        # 4. Canada Section 338.
        ca338_applies = False
        if country == "CA":
            for r in self._rules(country, "ca338", day):
                m = self._match(code, r.scope_lists)
                if not m:
                    continue
                if metal_applies:
                    lines.append(self._line(r, "not_charged", "Not charged on Section 232 goods (heading 9903.03.15)."))
                elif m == "partial":
                    lines.append(self._line(r, "needs_review", "Only some 10-digit lines under this code are on the Section 338 list."))
                else:
                    reason = "Listed in U.S. note 51(b). USMCA does not remove it."
                    if metal_possible or other_232:
                        reason += " Not charged if a Section 232 duty applies."
                    lines.append(self._line(r, "applies", reason))
                    ca338_applies = True

        # 5. Section 301 forced-labor action (all five supported origins).
        for r in self._rules(country, "forced_labor", day):
            if metal_applies:
                lines.append(self._line(r, "not_charged", "Not charged on goods subject to Section 232 (note 52(f))."))
                continue
            ex_b = self._match(code, ["FL301_EXEMPT_B"])
            ex_c = self._match(code, ["FL301_EXEMPT_C"])
            ex_e = self._match(code, ["FL301_EXEMPT_E"])
            if ex_b == "full":
                lines.append(self._line(r, "not_charged", "Exempt: listed in U.S. note 52(b)."))
                continue
            if country in ("MX", "CA") and usmca_free:
                alt = "9903.05.94" if country == "MX" else "9903.05.93"
                lines.append(self._line(r, "not_charged", f"Not charged on goods entered free of duty under USMCA ({alt}). If the goods do not qualify for USMCA, {r.rate_pct}% is added on top of the general rate."))
                continue
            reason = "Applies to all goods of this origin unless an exemption in U.S. note 52 covers them."
            status = "applies"
            if ex_b == "partial" or ex_c or ex_e:
                lines.append(self._line(r, "applies", reason))
                lines.append({
                    **self._line(r, "needs_review", ""),
                    "label": "Possible forced-labor duty exemption",
                    "rate": None, "rate_text": "", "rate_basis": "flag",
                    "reason": "This code appears in an exemption list in U.S. note 52 ((b), (c) or (e): specific products or pharmaceutical use). If your product is covered, the forced-labor duty is not charged.",
                })
                continue
            if metal_possible or other_232:
                reason += " Not charged if a Section 232 duty applies."
            lines.append(self._line(r, status, reason))

        # 6. Context rows: IEEPA, Section 122, proposals.
        for r in self.rules:
            if r.kind == "info" and r.country in (country, "ALL"):
                info.append(self._line(r, "info", f"{r.status.replace('_', ' ')}. {r.notes}".strip()))

        review_items = [ln for ln in lines if ln["status"] == "needs_review"]
        coverage = "needs_review" if review_items else "complete"
        return {
            "hts": hts,
            "country": country,
            "as_of": day.isoformat(),
            "lines": lines,
            "info": info,
            "coverage": coverage,
            "coverage_reason": (
                "Some extra duties depend on facts the app cannot check; see the flagged lines."
                if review_items else "All extra-duty rules in the table were checked for this code and origin."
            ),
        }


def amount_for(line: dict, entered_value: float, base_ad_valorem: float | None) -> dict:
    """Dollar amount for an 'applies' line. Never guesses."""
    rate = line.get("rate")
    if line.get("status") != "applies" or rate is None:
        return {"ok": False, "amount": None, "reason": "Not added."}
    if line.get("rate_basis") == "additional":
        return {"ok": True, "amount": round(entered_value * rate, 2), "effective_rate": rate}
    if line.get("rate_basis") == "total_cap":
        if base_ad_valorem is None:
            return {"ok": False, "amount": None,
                    "reason": "The combined 15% rule needs an ad valorem base rate; this line's base rate is per-unit."}
        extra = max(0.0, rate - base_ad_valorem)
        return {"ok": True, "amount": round(entered_value * extra, 2), "effective_rate": round(extra, 6)}
    return {"ok": False, "amount": None, "reason": "Flag only."}
