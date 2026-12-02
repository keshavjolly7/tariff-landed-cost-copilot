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
            f"- 10-digit confidence {_pct(top['score'])}, backed by {top.get('support', 0)} similar CBP ruling(s). "
            f"Closest cited rulings: {cites}."
        )
        if sugg8:
            out.append(f"- Duty line (8-digit): {sugg8[0]['hts']}, confidence {_pct(sugg8[0]['confidence'])}.")
        if len(sugg) > 1:
            out.append("- Other candidates: " + ", ".join(f"{s['hts']} ({_pct(s['score'])})" for s in sugg[1:3]) + ".")
        conf8 = sugg8[0]["confidence"] if sugg8 else top["score"]
        if conf8 < LOW_CONFIDENCE:
            out.append("- **Needs human review:** the closest rulings disagree, so treat this as a shortlist only.")
        out.append("- This is a suggestion, not a binding classification.")
    if cost_result and cost_result.get("found"):
        sch = cost_result["schedule"]
        out.append("")
        out.append(f"**Landed cost for {cost_result['hts']}** (rates from {sch['release_title']}, effective {sch['effective_date']}):")
        for c in cost_result.get("countries") or []:
            if c.get("computable"):
                out.append(f"- {c['origin_name']}: duty ${c['duty']:,.2f}, landed cost ${c['landed_cost']:,.2f}. {c['treatment_note']}")
            else:
                out.append(f"- {c['origin_name']}: duty not computed. {c.get('reason')}")
        out.append("- Freight, insurance and other fees are the amounts you entered. Section 301 duties, Section 232 duties, IEEPA tariffs and AD/CVD duties are not included.")
    else:
        out.append("")
        out.append("**Landed cost** was not computed because the tariff line was not found.")
    out.append("")
    out.append("*Decision support, not customs or legal advice.*")
    return "\n".join(out)


def explain(classify_result: dict, cost_result: dict | None) -> dict:
    tool = {"classify": classify_result, "landed_cost": cost_result}
    text = template_explain(classify_result, cost_result)
    source = "template"
    guard = check(text, tool)
    if os.environ.get("TARIFF_LLM", "").lower() in {"1", "true", "yes"} and (
        os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    ):
        # Optional and intentionally not wired in this build; the template is used.
        source = "template (LLM mode requested but not wired in this build)"
    if not guard["ok"]:
        return {"text": BLOCKED_MESSAGE, "source": source, "tool": tool, "guard": guard}
    return {"text": text, "source": source, "tool": tool, "guard": guard}
