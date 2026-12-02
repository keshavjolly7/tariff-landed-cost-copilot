"""Plain-language explanation of tool output. No new numbers are introduced here.

If OPENAI_API_KEY or ANTHROPIC_API_KEY is set, an optional LLM rewrite is
tried and then passed through the number check. If no key is set, or the
check fails, the template text is used.
"""
from __future__ import annotations

import os

from src.copilot.grounding import guarded


def template_explain(classify_result: dict, cost_result: dict | None) -> str:
    lines = []
    sugg = (classify_result or {}).get("suggestions") or []
    if not sugg:
        lines.append("No tariff-code suggestion was produced from past rulings.")
    else:
        top = sugg[0]
        cites = ", ".join(r["ruling_number"] for r in top.get("rulings", [])[:3]) or "no cited ruling"
        conf = top.get("score")
        conf_s = f"{conf * 100:.1f}%" if isinstance(conf, (int, float)) else "n/a"
        lines.append(
            f"The closest past CBP classification rulings point first to {top['hts']} "
            f"(confidence {conf_s} of the neighbour-vote, supported by {top.get('support', 0)} "
            f"similar ruling(s), including {cites}). This is a suggestion, not a binding classification."
        )
        if len(sugg) > 1:
            others = ", ".join(s["hts"] for s in sugg[1:3])
            lines.append(f"The next suggestions are {others}.")
    if cost_result and cost_result.get("found"):
        lines.append(
            f"Base duty for {cost_result['hts']} is taken from {cost_result['schedule']['release_title']}, "
            f"effective {cost_result['schedule']['effective_date']}. "
            "Section 301, 232, IEEPA and AD/CVD amounts are not included."
        )
        for c in cost_result.get("countries") or []:
            if c.get("computable"):
                lines.append(
                    f"{c['origin_name']}: duty ${c['duty']:,.2f}, estimated landed cost "
                    f"${c['landed_cost']:,.2f} ({c['treatment_note']} Freight, insurance and other fees "
                    f"are the amounts you entered.)"
                )
            else:
                lines.append(f"{c['origin_name']}: duty not computed ({c.get('reason')}).")
    else:
        lines.append("Landed cost was not computed because the tariff line was not found or not requested.")
    lines.append("This is decision support, not customs or legal advice.")
    return " ".join(lines)


def explain(classify_result: dict, cost_result: dict | None) -> dict:
    tool = {"classify": classify_result, "landed_cost": cost_result}
    text = template_explain(classify_result, cost_result)
    # Optional LLM path is attempted only when a key is present. The template
    # is always the fallback, and any model text is number-checked.
    model = os.environ.get("TARIFF_LLM_MODEL") or os.environ.get("OPENAI_MODEL")
    key = os.environ.get("OPENAI_API_KEY") or os.environ.get("ANTHROPIC_API_KEY")
    source = "template"
    if key and os.environ.get("TARIFF_LLM", "").lower() in {"1", "true", "yes"}:
        try:
            draft = _llm_draft(text, tool, model=model)
            checked = guarded(draft, tool)
            from src.copilot.grounding import check

            result = check(draft, tool)
            if result["ok"]:
                text = draft
                source = "llm"
            else:
                text = template_explain(classify_result, cost_result)
                source = "template_after_blocked_llm"
        except Exception:
            text = template_explain(classify_result, cost_result)
            source = "template_after_llm_error"
    return {"text": text, "source": source, "tool": tool}


def _llm_draft(template: str, tool: dict, model: str | None) -> str:
    # Intentionally tiny: the model may only rephrase the already-computed facts.
    # Import inside the function so the no-key path has no vendor dependency.
    raise RuntimeError("LLM draft is not wired in the no-key default; use the template.")
