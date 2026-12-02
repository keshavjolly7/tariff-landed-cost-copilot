"""Landed-cost calculator. All arithmetic is in this module, never in the LLM.

Freight, insurance and other fees are user inputs. The base duty uses official
Column 1 general rates, and the USMCA special rate (symbol S) for Mexico and
Canada when the schedule provides one.

With include_extra_duties=True the extra duties from data/extra_duties/
(Section 301, Section 232 metals, Section 338) are added as separate lines; lines
that depend on facts the app cannot see are flagged 'needs review' and are not
added. The default (False) keeps the original base-duty-only behaviour.
"""
from __future__ import annotations

from src.tariff.extra_duties import ExtraDuties, amount_for
from src.tariff.schedule import ParsedRate, TariffSchedule, format_hts

COUNTRIES = {
    "CN": {"name": "China", "treatment": "general"},
    "MX": {"name": "Mexico", "treatment": "usmca"},
    "CA": {"name": "Canada", "treatment": "usmca"},
    "IN": {"name": "India", "treatment": "general"},
    "VN": {"name": "Vietnam", "treatment": "general"},
}
ALL_ORIGINS = ("CN", "MX", "CA", "IN", "VN")

PHASE1_EXCLUSIONS = [
    "Section 301 additional duties (China lists in HTS Chapter 99) are not included.",
    "Section 232 additional duties (steel/aluminum) are not included.",
    "IEEPA or other Chapter 99 reciprocal/emergency duties are not included.",
    "Antidumping and countervailing duties (AD/CVD) are not included.",
    "Merchandise processing fee, harbor maintenance fee, and similar statutory fees are not computed; enter them under other fees if you want them in the total.",
    "USMCA rates assume the goods qualify under USMCA rules of origin. This app does not check origin.",
]

EXTRA_EXCLUSIONS = [
    "Antidumping and countervailing duties (AD/CVD) are not included.",
    "Section 232 duties on autos and parts, trucks, wood, semiconductors, patented drugs and drones are flagged for review, not added.",
    "Section 232 metals outside chapters 72-76 are flagged for review (they apply only if the metal is at least 15% of the weight), not added.",
    "Product-specific USTR exclusions and note 52 exemptions that depend on a product description are flagged, not applied.",
    "IEEPA tariffs are not collected since Feb 24, 2026, and the Section 122 surcharge expired at the close of Jul 23, 2026, so neither is added.",
    "Merchandise processing fee, harbor maintenance fee, and similar statutory fees are not computed; enter them under other fees if you want them in the total.",
    "USMCA rates assume the goods qualify under USMCA rules of origin. This app does not check origin.",
]

_EXTRA: ExtraDuties | None = None


def extra_table() -> ExtraDuties:
    global _EXTRA
    if _EXTRA is None:
        _EXTRA = ExtraDuties()
    return _EXTRA


def _base_ad_valorem(rate: ParsedRate | None) -> float | None:
    if rate is None:
        return None
    if rate.kind == "free":
        return 0.0
    if rate.kind == "ad_valorem":
        return rate.ad_valorem
    return None


def apply_extra_duties(row: dict, hts: str, origin: str, rate: ParsedRate | None, entered_value: float,
                       table: ExtraDuties | None = None) -> None:
    """Add extra-duty lines and totals to one country row (in place)."""
    table = table or extra_table()
    usmca_free = origin in ("MX", "CA") and rate is not None and rate.kind == "free"
    got = table.lookup(hts, origin, usmca_free=usmca_free)
    base_adv = _base_ad_valorem(rate)
    lines = []
    extra_total = 0.0
    extra_ok = True
    for ln in got["lines"]:
        ln = dict(ln)
        if ln["status"] == "applies":
            amt = amount_for(ln, entered_value, base_adv)
            ln["amount"] = amt["amount"]
            ln["effective_rate"] = amt.get("effective_rate")
            if amt["ok"]:
                extra_total += amt["amount"]
            else:
                extra_ok = False
                ln["status"] = "needs_review"
                ln["reason"] = (ln.get("reason") or "") + " " + amt["reason"]
        else:
            ln["amount"] = None
        lines.append(ln)
    coverage = "needs_review" if any(l["status"] == "needs_review" for l in lines) else "complete"
    row["extra_lines"] = lines
    row["extra_info"] = got["info"]
    row["extra_coverage"] = coverage
    row["extra_duty"] = round(extra_total, 2)
    row["extra_all_computed"] = extra_ok
    row["extra_rate_total"] = round(sum((l.get("effective_rate") or 0.0) for l in lines if l["status"] == "applies"), 6)


def duty_amount(rate: ParsedRate, entered_value: float, quantity: float | None) -> dict:
    """Compute duty in USD, or explain why it cannot be computed."""
    if rate.kind == "free":
        return {"ok": True, "duty": 0.0, "basis": "Free"}
    if rate.kind == "ad_valorem":
        if rate.ad_valorem is None:
            return {"ok": False, "duty": None, "reason": "Ad valorem rate was not parsed."}
        return {
            "ok": True,
            "duty": round(entered_value * rate.ad_valorem, 2),
            "basis": f"{rate.ad_valorem * 100:.4g}% of entered value ${entered_value:,.2f}",
        }
    if rate.kind in {"specific", "compound"}:
        if quantity is None:
            return {
                "ok": False,
                "duty": None,
                "reason": f"This rate is {rate.raw}, which needs a quantity in {rate.unit or 'the scheduled unit'}.",
            }
        if rate.amount is None:
            return {"ok": False, "duty": None, "reason": "Per-unit amount was not parsed."}
        specific = quantity * rate.amount
        ad_val = entered_value * (rate.ad_valorem or 0.0)
        duty = specific + ad_val
        bits = [f"{quantity:g} × ${rate.amount:g} per {rate.unit or 'unit'} = ${specific:,.2f}"]
        if rate.kind == "compound" and rate.ad_valorem:
            bits.append(f"{rate.ad_valorem * 100:.4g}% of entered value = ${ad_val:,.2f}")
        return {"ok": True, "duty": round(duty, 2), "basis": " + ".join(bits)}
    return {
        "ok": False,
        "duty": None,
        "reason": rate.reason or f"Rate '{rate.raw}' is not a simple computable rate (kind={rate.kind}).",
    }


def _rate_for_country(schedule: TariffSchedule, hts: str, origin: str) -> dict:
    info = COUNTRIES[origin]
    looked = schedule.lookup(hts)
    if not looked.get("found"):
        return {"ok": False, "rate": None, "lookup": looked, "treatment": "not_found"}
    if info["treatment"] == "general":
        parsed = ParsedRate(**looked["general"]) if isinstance(looked["general"], dict) else looked["general"]
        return {
            "ok": True,
            "rate": parsed,
            "rate_raw": looked["general_raw"],
            "treatment": "general",
            "treatment_note": "Column 1 general (most-favoured-nation) rate.",
            "lookup": looked,
        }
    # USMCA
    parsed = ParsedRate(**looked["usmca"]) if isinstance(looked["usmca"], dict) else looked["usmca"]
    note = looked.get("usmca_note")
    labels = {
        "usmca_s": "USMCA special rate (symbol S), if the goods originate under USMCA.",
        "no_special_column": "No special rate is printed; using the general rate.",
        "no_change": "Special column says 'No change'; using the general rate.",
        "s_no_change": "USMCA symbol S is present but says 'No change'; using the general rate.",
        "no_usmca_s": "No USMCA symbol S on this line; using the general rate.",
        "usmca_splus": "USMCA symbol S+ only; rate not guessed.",
    }
    return {
        "ok": parsed.kind != "needs_review",
        "rate": parsed,
        "rate_raw": looked.get("usmca_raw") or looked["general_raw"],
        "treatment": note,
        "treatment_note": labels.get(note, note),
        "lookup": looked,
    }


def compare_countries(
    schedule: TariffSchedule,
    hts: str,
    entered_value: float,
    quantity: float | None = None,
    freight: float = 0.0,
    insurance: float = 0.0,
    other_fees: float = 0.0,
    origins: tuple[str, ...] = ("CN", "MX", "CA"),
    include_extra_duties: bool = False,
) -> dict:
    if entered_value < 0 or freight < 0 or insurance < 0 or other_fees < 0:
        raise ValueError("Money amounts must be zero or positive.")
    if quantity is not None and quantity < 0:
        raise ValueError("Quantity must be zero or positive.")

    lookup = schedule.lookup(hts)
    results = []
    for origin in origins:
        if origin not in COUNTRIES:
            raise ValueError(f"Unsupported origin {origin}. Supported: {', '.join(ALL_ORIGINS)}.")
        chosen = _rate_for_country(schedule, hts, origin)
        row = {
            "origin": origin,
            "origin_name": COUNTRIES[origin]["name"],
            "treatment": chosen.get("treatment"),
            "treatment_note": chosen.get("treatment_note"),
            "rate_raw": chosen.get("rate_raw"),
            "rate_kind": chosen["rate"].kind if chosen.get("rate") else None,
        }
        if not lookup.get("found"):
            row.update(computable=False, duty=None, landed_cost=None, reason=lookup.get("reason"))
        elif chosen.get("rate") is None:
            row.update(computable=False, duty=None, landed_cost=None, reason="No rate.")
        else:
            calc = duty_amount(chosen["rate"], entered_value, quantity)
            if not calc["ok"]:
                row.update(computable=False, duty=None, landed_cost=None, reason=calc["reason"], basis=None)
            else:
                landed = round(entered_value + calc["duty"] + freight + insurance + other_fees, 2)
                row.update(
                    computable=True,
                    duty=calc["duty"],
                    basis=calc["basis"],
                    entered_value=entered_value,
                    freight=freight,
                    insurance=insurance,
                    other_fees=other_fees,
                    landed_cost=landed,
                    reason=None,
                )
        if include_extra_duties and lookup.get("found"):
            apply_extra_duties(row, hts, origin, chosen.get("rate"), entered_value)
            if row.get("computable"):
                base = row["duty"]
                row["base_duty"] = base
                row["duty"] = round(base + row["extra_duty"], 2)
                row["landed_cost"] = round(entered_value + row["duty"] + freight + insurance + other_fees, 2)
                # Arithmetic self-check: the parts must add up to the total shown.
                parts = round(base + sum(l["amount"] or 0.0 for l in row["extra_lines"] if l["status"] == "applies"), 2)
                row["arithmetic_ok"] = abs(parts - row["duty"]) < 0.005
            else:
                row["base_duty"] = None
        results.append(row)

    out = {
        "hts": format_hts(hts) if lookup.get("found") else hts,
        "description": lookup.get("description_path") or lookup.get("description"),
        "entered_value": entered_value,
        "quantity": quantity,
        "freight": freight,
        "insurance": insurance,
        "other_fees": other_fees,
        "countries": results,
        "exclusions": PHASE1_EXCLUSIONS,
        "schedule": lookup.get("schedule") or schedule.provenance(),
        "found": bool(lookup.get("found")),
    }
    if include_extra_duties:
        table = extra_table()
        out["exclusions"] = EXTRA_EXCLUSIONS
        out["extra_duties"] = table.provenance()
        out["rates_as_of"] = table.as_of
        out["coverage"] = (
            "needs_review" if any(c.get("extra_coverage") == "needs_review" for c in results) else "complete"
        )
    return out
