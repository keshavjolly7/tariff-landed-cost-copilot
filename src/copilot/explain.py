"""Plain-language explanation of tool output. No new numbers are introduced here.

The text is built from a template and then passed through the number check
(`grounding.check`): every number, tariff code, date and ruling ID must appear in
the tool results. If something does not, the generated wording is replaced by a fixed
message. An optional LLM rewrite exists behind TARIFF_LLM=1 plus a key; it is off by
default, is not wired to any vendor in this build, and would face the same check.
"""
from __future__ import annotations

import os

from src.copilot.grounding import BLOCKED_MESSAGE, check

LOW_CONFIDENCE = 0.30   # below this share of the weighted vote the app asks for human review


def _pct(x) -> str:
    return f"{float(x) * 100:.1f}%"


def template_explain(classify_result: dict, cost_result: dict | None) -> str:
    out = []
    sugg = (classify_result or {}).get("suggestions") or []
    sugg8 = (classify_result or {}).get("suggestions_8digit") or []
    if not sugg:
        out.append("**No tariff-code suggestion** was produced from past rulings.")
    else:
        top = sugg[0]
        cites = ", ".join(r["ruling_number"] for r in top.get("rulings", [])[:3]) or "none"
        out.append(f"**Suggested code (10-digit):** {top['hts']}")
        out.append(
            f"- Share of the similar-ruling vote for this 10-digit code: {_pct(top['score'])}, backed by {top.get('support', 0)} similar CBP ruling(s). "
            f"Closest cited rulings: {cites}."
        )
        if sugg8:
            out.append(
                f"- Duty-line score (8-digit {sugg8[0]['hts']}): {_pct(sugg8[0]['confidence'])}. This is the score behind the review flag and the Accuracy tab. "
                "It also mixes in a match to the official HTS wording and is then rescaled, so it can be lower than the similar-ruling share."
            )
        if len(sugg) > 1:
            out.append("- Other candidates (share of the similar-ruling vote): " + ", ".join(f"{s['hts']} ({_pct(s['score'])})" for s in sugg[1:3]) + ".")
        conf8 = sugg8[0]["confidence"] if sugg8 else top["score"]
        if conf8 < LOW_CONFIDENCE:
            code8 = sugg8[0]["hts"] if sugg8 else top["hts"]
            out.append(
                f"- **Needs human review:** the duty-line score for {code8} is {_pct(conf8)}, under the {LOW_CONFIDENCE:.0%} line on the Accuracy tab. "
                "Treat this as a shortlist only."
            )
        out.append("- This is a suggestion, not a binding classification.")
    if cost_result and cost_result.get("found"):
        sch = cost_result["schedule"]
        out.append("")
        out.append(f"**Landed cost for {cost_result['hts']}** (rates from {sch['release_title']}, effective {sch['effective_date']}):")
        with_extra = "rates_as_of" in cost_result
        if with_extra:
            out.append(f"- Extra duties use the table dated {cost_result['rates_as_of']}.")
        for c in cost_result.get("countries") or []:
            if not c.get("computable"):
                out.append(f"- {c['origin_name']}: duty not computed. {c.get('reason')}")
                continue
            if with_extra and "base_duty" in c:
                out.append(
                    f"- {c['origin_name']}: base duty ${c['base_duty']:,.2f} + extra duties ${c['extra_duty']:,.2f} "
                    f"= total duty ${c['duty']:,.2f}, landed cost ${c['landed_cost']:,.2f}. {c['treatment_note']}"
                )
                for ln in c.get("extra_lines") or []:
                    if ln["status"] == "applies" and ln.get("amount") is not None:
                        out.append(f"  - {ln['label']} ({ln['heading']}, {ln['rate_text']}): ${ln['amount']:,.2f}.")
                    elif ln["status"] == "needs_review":
                        rate = f", {ln['rate_text']}" if ln.get("rate_text") else ""
                        out.append(f"  - Needs review, not added: {ln['label']} ({ln['heading']}{rate}).")
            else:
                out.append(f"- {c['origin_name']}: duty ${c['duty']:,.2f}, landed cost ${c['landed_cost']:,.2f}. {c['treatment_note']}")
        if with_extra:
            out.append("- Freight, insurance and other fees are the amounts you entered. AD/CVD duties are not included. IEEPA tariffs are no longer collected.")
        else:
            out.append("- Freight, insurance and other fees are the amounts you entered. Section 301 duties, Section 232 duties, IEEPA tariffs and AD/CVD duties are not included.")
    else:
        out.append("")
        out.append("**Landed cost** was not computed because the tariff line was not found.")
    out.append("")
    out.append("*Decision support, not customs or legal advice.*")
    return "\n".join(out)


def sheet_claims(cost_result: dict | None) -> str:
    """Every number the duty breakdown sheet displays, as plain text.

    The app runs this text through the same number check as the summary, so a
    figure on the sheet that the calculator did not return would be caught.
    """
    if not cost_result or not cost_result.get("found"):
        return ""
    out = []
    if cost_result.get("rates_as_of"):
        out.append(f"Rates as of {cost_result['rates_as_of']}.")
    for c in cost_result.get("countries") or []:
        if not c.get("computable"):
            continue
        bits = [f"{c['origin_name']}: value ${c.get('entered_value', 0):,.2f}"]
        if "base_duty" in c:
            bits.append(f"base duty ${c['base_duty']:,.2f}")
            for ln in c.get("extra_lines") or []:
                if ln["status"] == "applies" and ln.get("amount") is not None:
                    bits.append(f"{ln['heading']} {ln['rate_text']} ${ln['amount']:,.2f}")
                elif ln["status"] == "needs_review" and ln.get("rate_text"):
                    bits.append(f"{ln['heading']} {ln['rate_text']} not added")
        bits.append(f"total duty ${c['duty']:,.2f}")
        bits.append(f"freight ${c.get('freight', 0):,.2f}, insurance ${c.get('insurance', 0):,.2f}, fees ${c.get('other_fees', 0):,.2f}")
        bits.append(f"landed ${c['landed_cost']:,.2f}")
        out.append("; ".join(bits) + ".")
    return "\n".join(out)


def arithmetic_ok(cost_result: dict | None) -> bool:
    """Base duty + added extra lines = total duty, and value + duty + costs = landed cost."""
    if not cost_result or not cost_result.get("found"):
        return True
    for c in cost_result.get("countries") or []:
        if not c.get("computable"):
            continue
        if "base_duty" in c:
            parts = c["base_duty"] + sum(l["amount"] or 0.0 for l in c.get("extra_lines") or [] if l["status"] == "applies")
            if abs(round(parts, 2) - c["duty"]) > 0.005:
                return False
        landed = c.get("entered_value", 0) + c["duty"] + c.get("freight", 0) + c.get("insurance", 0) + c.get("other_fees", 0)
        if abs(round(landed, 2) - c["landed_cost"]) > 0.005:
            return False
    return True


def explain(classify_result: dict, cost_result: dict | None) -> dict:
    tool = {"classify": classify_result, "landed_cost": cost_result, "review_threshold": LOW_CONFIDENCE}
    text = template_explain(classify_result, cost_result)
    source = "template"
    guard = check(text, tool)
    if os.environ.get("TARIFF_LLM", "").lower() in {"1", "true", "yes"} and (
        os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    ):
        # Optional and intentionally not wired in this build; the template is used.
        source = "template (LLM mode requested but not wired in this build)"
    sheet_guard = check(sheet_claims(cost_result), tool)
    arith = arithmetic_ok(cost_result)
    if not guard["ok"]:
        return {"text": BLOCKED_MESSAGE, "source": source, "tool": tool, "guard": guard,
                "sheet_guard": sheet_guard, "arithmetic_ok": arith}
    return {"text": text, "source": source, "tool": tool, "guard": guard,
            "sheet_guard": sheet_guard, "arithmetic_ok": arith}
