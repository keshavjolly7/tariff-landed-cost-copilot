"""Landed-cost calculator. All arithmetic is in this module, never in the LLM.

Freight, insurance and other fees are user inputs. Phase 1 uses official
Column 1 general rates, and the USMCA special rate (symbol S) for Mexico
and Canada when the schedule provides one. Extra 301/232/IEEPA/ADCVD
duties are not calculated.
"""
from __future__ import annotations

from src.tariff.schedule import ParsedRate, TariffSchedule, format_hts

COUNTRIES = {
    "CN": {"name": "China", "treatment": "general"},
    "MX": {"name": "Mexico", "treatment": "usmca"},
    "CA": {"name": "Canada", "treatment": "usmca"},
}

PHASE1_EXCLUSIONS = [
    "Section 301 additional duties (China lists in HTS Chapter 99) are not included.",
    "Section 232 additional duties (steel/aluminum) are not included.",
    "IEEPA or other Chapter 99 reciprocal/emergency duties are not included.",
    "Antidumping and countervailing duties (AD/CVD) are not included.",
    "Merchandise processing fee, harbor maintenance fee, and similar statutory fees are not computed; enter them under other fees if you want them in the total.",
    "USMCA rates assume the goods qualify under USMCA rules of origin. This app does not check origin.",
]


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
) -> dict:
    if entered_value < 0 or freight < 0 or insurance < 0 or other_fees < 0:
        raise ValueError("Money amounts must be zero or positive.")
    if quantity is not None and quantity < 0:
        raise ValueError("Quantity must be zero or positive.")

    lookup = schedule.lookup(hts)
    results = []
    for origin in origins:
        if origin not in COUNTRIES:
            raise ValueError(f"Unsupported origin {origin}. Phase 1 supports CN, MX, CA.")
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
        results.append(row)

    return {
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
