"""Retrieval-plus-LLM reranker for 8-digit HTS suggestions.

1. Word-level TF-IDF (the existing hybrid classifier) retrieves similar past
   CBP rulings and official HTS article lines.
2. An LLM is shown only that candidate set and asked for the top 3 eight-digit
   codes, each with ruling citations drawn from the retrieved rulings.
3. Code then drops any suggested code that is not in the official HTS snapshot
   and any citation that was not in the retrieved set. Invalid answers never
   leave this module.

The live Streamlit app does not call this path: it still runs with no API key.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from src.classify.hybrid import HybridClassifier
from src.classify.providers import LLMProvider, ProviderError
from src.tariff.schedule import TariffSchedule, digits

MAX_CHARS = 2000
PROMPT_VERSION = "rerank-v1"

PROMPT_HEADER = (
    "You are a customs classification assistant. You are given a product description "
    "and a closed candidate list built from past CBP CROSS rulings and official HTS "
    "article text. Choose the three best 8-digit HTSUS codes FROM THE CANDIDATE LIST "
    "ONLY, best first, written as XXXX.XX.XX. For each code, cite one or more ruling "
    "numbers FROM THE RETRIEVED RULINGS that support it. If a candidate HTS line has "
    "no ruling, you may still pick it and leave rulings empty. Do not invent codes or "
    "ruling numbers.\n"
    "Reply with JSON only, in this form:\n"
    '{"suggestions": ['
    '{"code": "XXXX.XX.XX", "rulings": ["N123456"], "reason": "short"}, '
    '{"code": "XXXX.XX.XX", "rulings": ["N123456"], "reason": "short"}, '
    '{"code": "XXXX.XX.XX", "rulings": ["N123456"], "reason": "short"}'
    '], "confidence": 0.0}\n\n'
)


def format_8(code: str) -> str | None:
    d = digits(code)
    if len(d) < 8:
        return None
    return f"{d[:4]}.{d[4:6]}.{d[6:8]}"


def valid_8digit_codes(schedule: TariffSchedule) -> set[str]:
    return {line.hts_digits[:8] for line in schedule.rows if len(line.hts_digits) >= 8}


def parse_rerank_answer(content: str) -> dict | None:
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip())
    try:
        obj = json.loads(t)
    except Exception:
        return None
    raw = obj.get("suggestions")
    if raw is None and obj.get("codes"):
        raw = [{"code": c, "rulings": []} for c in obj.get("codes") or []]
    if not isinstance(raw, list) or not raw:
        return None
    suggestions = []
    for item in raw[:3]:
        if isinstance(item, str):
            suggestions.append({"code": item, "rulings": [], "reason": ""})
            continue
        if not isinstance(item, dict):
            continue
        rulings = item.get("rulings") or item.get("citations") or []
        if isinstance(rulings, str):
            rulings = [rulings]
        suggestions.append({
            "code": str(item.get("code") or ""),
            "rulings": [str(r) for r in rulings if r],
            "reason": str(item.get("reason") or ""),
        })
    if not suggestions:
        return None
    conf = obj.get("confidence")
    try:
        conf = float(conf) if conf is not None else None
    except (TypeError, ValueError):
        conf = None
    if conf is not None and conf > 1:
        conf = conf / 100.0
    if conf is not None and not 0 <= conf <= 1:
        conf = None
    return {"suggestions": suggestions, "confidence": conf}


@dataclass
class Retrieved:
    description: str
    rulings: list[dict]
    hts_lines: list[dict]
    retrieval_codes: list[str]


def _d8(code: str | None) -> str:
    return digits(code or "")[:8]


def review_flag(validated: dict, tfidf_top1: str | None) -> dict:
    """Flag the answer for human review when the reranker and TF-IDF disagree on top-1.

    EXPLORATORY rule: it was chosen and measured on the same 494 test letters it
    is reported on (outputs/rerank_review_rules_gemini-3.5-flash-lite.json).
    There the two top-1s agreed on 284 of 494 letters (57.5%), and the shared
    top-1 was right on 211 of those 284 (74.3%, 95% Wilson 68.9% to 79.0%).
    Agreement does not mean the code is right, and every answer still needs a
    person to confirm it.
    """
    codes = validated.get("codes") or []
    rerank_top1 = codes[0] if codes else None
    # tfidf_top1 is the TF-IDF copilot's own top-1 (hybrid.suggest), the same
    # value the review-rule analysis compared against.
    agree = rerank_top1 is not None and tfidf_top1 is not None and _d8(rerank_top1) == _d8(tfidf_top1)
    reasons = [] if agree else [
        f"The reranker's top suggestion ({rerank_top1 or 'none'}) differs from the "
        f"TF-IDF top suggestion ({tfidf_top1 or 'none'})."
    ]
    return {
        "tfidf_top1": tfidf_top1,
        "needs_human_review": not agree,
        "review_reasons": reasons,
    }


class RetrievalReranker:
    def __init__(
        self,
        hybrid: HybridClassifier,
        schedule: TariffSchedule,
        provider: LLMProvider,
        k_rulings: int = 15,
        k_hts: int = 10,
    ):
        self.hybrid = hybrid
        self.schedule = schedule
        self.provider = provider
        self.k_rulings = k_rulings
        self.k_hts = k_hts
        self.valid8 = valid_8digit_codes(schedule)
        self.article = {format_8(c) or c: t for c, t in schedule.article_catalog(8)}

    def retrieve(self, description: str) -> Retrieved:
        text = (description or "").strip()[:MAX_CHARS]
        pred = self.hybrid.suggest(text, top_n=max(3, self.k_hts), explain=True)
        rulings = list(pred.get("neighbors") or [])[: self.k_rulings]
        codes: list[str] = []
        for s in pred.get("suggestions_8digit") or []:
            c = format_8(s.get("hts") or "")
            if c and c not in codes:
                codes.append(c)
        hts_lines = []
        if getattr(self.hybrid, "catalog", None) and hasattr(self.hybrid, "av"):
            # Hybrid already blended article text when lam > 0; still list top article hits.
            pass
        # Rank official article lines with the same word TF-IDF used by the hybrid, if fitted.
        if hasattr(self.hybrid, "av"):
            qa = (self.hybrid.am @ self.hybrid.av.transform([text]).T).toarray().ravel()
            order = qa.argsort()[::-1][: self.k_hts]
            for i in order:
                code = format_8(self.hybrid.art_codes[int(i)])
                if not code:
                    continue
                hts_lines.append({
                    "hts8": code,
                    "article_text": (self.hybrid.art_text.get(self.hybrid.art_codes[int(i)], "") or "")[:240],
                    "similarity": round(float(qa[int(i)]), 4),
                })
                if code not in codes:
                    codes.append(code)
        else:
            for c in codes[: self.k_hts]:
                hts_lines.append({"hts8": c, "article_text": (self.article.get(c) or "")[:240], "similarity": None})
        # Keep retrieval codes that actually exist in the schedule.
        retrieval_codes = [c for c in codes if digits(c)[:8] in self.valid8]
        return Retrieved(description=text, rulings=rulings, hts_lines=hts_lines, retrieval_codes=retrieval_codes)

    def build_prompt(self, retrieved: Retrieved) -> str:
        ruling_lines = []
        for r in retrieved.rulings:
            ruling_lines.append(
                f"- {r.get('ruling_number')} | {format_8(r.get('hts8') or r.get('hts') or '')} | "
                f"{(r.get('subject') or '')[:160]}"
            )
        hts_lines = []
        for h in retrieved.hts_lines:
            hts_lines.append(f"- {h['hts8']} | {(h.get('article_text') or '')[:200]}")
        candidates = ", ".join(retrieved.retrieval_codes) or "(none)"
        return (
            PROMPT_HEADER
            + "Product description:\n"
            + retrieved.description
            + "\n\nCandidate 8-digit codes (choose only from this list):\n"
            + candidates
            + "\n\nRetrieved CBP rulings:\n"
            + ("\n".join(ruling_lines) or "(none)")
            + "\n\nRetrieved HTS article lines:\n"
            + ("\n".join(hts_lines) or "(none)")
            + "\n"
        )

    def validate(self, parsed: dict | None, retrieved: Retrieved) -> dict:
        allowed_rulings = {r.get("ruling_number") for r in retrieved.rulings if r.get("ruling_number")}
        allowed_codes = set(retrieved.retrieval_codes)
        kept = []
        dropped_invalid = []
        dropped_not_retrieved = []
        dropped_citations = []
        if parsed:
            for item in parsed["suggestions"]:
                code = format_8(item.get("code") or "")
                if not code or digits(code)[:8] not in self.valid8:
                    dropped_invalid.append(item.get("code"))
                    continue
                if allowed_codes and code not in allowed_codes:
                    dropped_not_retrieved.append(code)
                    continue
                cites = []
                for rid in item.get("rulings") or []:
                    if rid in allowed_rulings:
                        cites.append(rid)
                    else:
                        dropped_citations.append(rid)
                if code not in {k["hts8"] for k in kept}:
                    kept.append({
                        "hts8": code,
                        "hts": code,
                        "rulings": cites,
                        "reason": item.get("reason") or "",
                        "source": "llm",
                    })
        # Fill from retrieval order so the output always has up to 3 valid schedule codes.
        for code in retrieved.retrieval_codes:
            if len(kept) >= 3:
                break
            if code in {k["hts8"] for k in kept}:
                continue
            cites = [r["ruling_number"] for r in retrieved.rulings if format_8(r.get("hts8") or r.get("hts") or "") == code]
            kept.append({
                "hts8": code,
                "hts": code,
                "rulings": cites[:5],
                "reason": "Filled from TF-IDF retrieval after validation.",
                "source": "retrieval_fallback",
            })
        return {
            "suggestions_8digit": kept[:3],
            "codes": [k["hts8"] for k in kept[:3]],
            "dropped_invalid": dropped_invalid,
            "dropped_not_retrieved": dropped_not_retrieved,
            "dropped_citations": dropped_citations,
            "confidence": None if not parsed else parsed.get("confidence"),
        }

    def suggest(self, description: str) -> dict:
        text = (description or "").strip()
        if not text:
            return {"ok": False, "reason": "No part description was provided.", "suggestions_8digit": [], "codes": []}
        retrieved = self.retrieve(text)
        prompt = self.build_prompt(retrieved)
        raw = None
        parsed = None
        error = None
        try:
            raw = self.provider.complete(prompt)
            parsed = parse_rerank_answer(raw)
        except ProviderError as e:
            error = str(e)
        validated = self.validate(parsed, retrieved)
        tfidf = self.hybrid.suggest(text[:MAX_CHARS], top_n=3, explain=False)
        tfidf_s8 = tfidf.get("suggestions_8digit") or []
        tfidf_top1 = format_8(tfidf_s8[0].get("hts") or "") if tfidf_s8 else None
        review = review_flag(validated, tfidf_top1)
        return {
            **review,
            "ok": True,
            "method": "tfidf_retrieve_plus_llm_rerank",
            "prompt_version": PROMPT_VERSION,
            "provider": getattr(self.provider, "name", "unknown"),
            "model": getattr(self.provider, "model", ""),
            "retrieved_rulings": [r.get("ruling_number") for r in retrieved.rulings],
            "retrieved_codes": retrieved.retrieval_codes,
            "raw": raw,
            "parsed": parsed,
            "provider_error": error,
            **validated,
        }
