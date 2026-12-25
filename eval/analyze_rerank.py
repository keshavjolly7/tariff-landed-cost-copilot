"""Review-rule analysis of the reranker eval (no API calls).

Reads eval/cache/rerank_gemini_gemini-3.5-flash-lite.jsonl, recomputes retrieval
locally (deterministic TF-IDF) to see what validation dropped or filled in, and
evaluates simple human-review rules at the 8-digit level.

The review rules were compared on the same 494 test letters they are reported
on, so every rule here is EXPLORATORY and needs checking on new letters.

    python eval/run_rerank_eval.py --score-only --provider gemini
    python eval/analyze_rerank.py

Writes outputs/rerank_review_rules_gemini-3.5-flash-lite.json.
"""
import json, sys, math
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.run_llm_baseline import hit, tally, test_set_and_train, mcnemar_exact
from src.classify.evaluate import FINAL_CONFIG, wilson
from src.classify.hybrid import HybridClassifier
from src.classify.rerank import RetrievalReranker, format_8
from src.classify.providers import MockProvider
from src.tariff.schedule import TariffSchedule, digits

CACHE = ROOT / "eval/cache/rerank_gemini_gemini-3.5-flash-lite.jsonl"
OUT = ROOT / "outputs" / "rerank_review_rules_gemini-3.5-flash-lite.json"

answers = {}
for line in CACHE.read_text().splitlines():
    if line.strip():
        rec = json.loads(line)
        if rec.get("prompt_version") == "rerank-v1":
            answers[rec["ruling_number"]] = rec

train_all, test = test_set_and_train()
assert len(test) == 494
missing = [r["ruling_number"] for r in test if r["ruling_number"] not in answers]
if missing:
    print(f"INCOMPLETE: {len(missing)} of 494 missing"); sys.exit(2)

schedule = TariffSchedule()
catalog = schedule.article_catalog(8)
hybrid = HybridClassifier(FINAL_CONFIG, catalog).fit(train_all)
rr = RetrievalReranker(hybrid, schedule, MockProvider("{}"))

plain = {}
for line in (ROOT / "eval/cache/gemini-3.5-flash-lite.jsonl").read_text().splitlines():
    if line.strip():
        rec = json.loads(line)
        plain[rec["ruling_number"]] = (rec.get("parsed") or {}).get("codes") or []

cases = []
val = {"letters": 0, "llm_suggestions": 0, "dropped_not_in_schedule": 0, "dropped_not_in_candidate_list": 0,
       "dropped_duplicate": 0, "letters_with_any_drop": 0, "unparseable_replies": 0,
       "provider_errors": 0, "letters_top1_from_retrieval_fallback": 0, "letters_any_fallback_fill": 0,
       "dropped_citations": 0, "chapter99_codes_suggested_by_llm": 0}
for r in test:
    a = answers[r["ruling_number"]]
    ret = rr.retrieve(r["query"])
    parsed = a.get("parsed")
    v = rr.validate(parsed, ret)
    # sanity: recomputed validated codes must equal cached codes
    assert v["codes"] == (a.get("codes") or []), r["ruling_number"]
    val["letters"] += 1
    val["provider_errors"] += bool(a.get("provider_error"))
    if parsed is None:
        val["unparseable_replies"] += 1
    else:
        allowed = set(ret.retrieval_codes)
        seen = set()
        dropped_here = 0
        for item in parsed["suggestions"]:
            val["llm_suggestions"] += 1
            c = format_8(item.get("code") or "")
            if c and digits(c)[:4] == "9903":
                val["chapter99_codes_suggested_by_llm"] += 1
            if not c or digits(c)[:8] not in rr.valid8:
                val["dropped_not_in_schedule"] += 1; dropped_here += 1
            elif allowed and c not in allowed:
                val["dropped_not_in_candidate_list"] += 1; dropped_here += 1
            elif c in seen:
                val["dropped_duplicate"] += 1
            seen.add(c)
        val["letters_with_any_drop"] += dropped_here > 0
    val["dropped_citations"] += len(v["dropped_citations"])
    srcs = [s.get("source") for s in a.get("suggestions_8digit") or []]
    val["letters_any_fallback_fill"] += "retrieval_fallback" in srcs
    val["letters_top1_from_retrieval_fallback"] += bool(srcs) and srcs[0] == "retrieval_fallback"

    p = hybrid.suggest(r["query"], top_n=3, explain=False)
    s8 = p["suggestions_8digit"]
    cases.append({
        "ruling_number": r["ruling_number"], "truth": r["hts"],
        "rerank": {"codes": a.get("codes") or []},
        "copilot": {"codes": [s["hts"] for s in s8]},
        "llm": {"codes": plain.get(r["ruling_number"], [])},
        "rerank_conf": None if not parsed else parsed.get("confidence"),
        "copilot_conf": s8[0]["confidence"] if s8 else 0.0,
        "rerank_raw_top1": (format_8(parsed["suggestions"][0]["code"]) if parsed and parsed["suggestions"] else None),
        "unparseable": parsed is None,
        "top1_fallback": bool(srcs) and srcs[0] == "retrieval_fallback",
    })

def d8(c):
    return digits(c or "")[:8]

def subset_stats(sub):
    n = len(sub)
    if n == 0:
        return {"n": 0}
    out = {"n": n}
    for key in ("rerank", "copilot"):
        c = sum(hit(x["truth"], x[key]["codes"], 8, 1) for x in sub)
        lo, hi = wilson(c, n)
        out[f"{key}_top1_8_correct"] = c
        out[f"{key}_top1_8"] = round(c / n, 4)
        out[f"{key}_top1_8_ci95"] = [round(lo, 4), round(hi, 4)]
    c3 = sum(hit(x["truth"], x["rerank"]["codes"], 8, 3) for x in sub)
    out["rerank_top3_8_correct"] = c3
    out["rerank_top3_8"] = round(c3 / n, 4)
    return out

def rule(name, flag_fn, desc):
    auto = [x for x in cases if not flag_fn(x)]
    flagged = [x for x in cases if flag_fn(x)]
    # oracle on flagged: if a reviewer always picked the right one of the two top-1s when either is right
    return {"rule": name, "description": desc,
            "auto_accepted": subset_stats(auto), "flagged_for_review": subset_stats(flagged),
            "coverage_auto_accepted": round(len(auto) / len(cases), 4)}

rules = []
rules.append(rule("disagree_top1",
    lambda x: d8(x["rerank"]["codes"][0] if x["rerank"]["codes"] else "") != d8(x["copilot"]["codes"][0] if x["copilot"]["codes"] else ""),
    "Flag when reranker top-1 (after validation) differs from TF-IDF copilot top-1."))
rules.append(rule("unparseable_or_top1_fallback",
    lambda x: x["unparseable"] or x["top1_fallback"],
    "Flag when the LLM reply could not be parsed or the top-1 came from retrieval fallback."))
for thr in (0.7, 0.8, 0.9):
    rules.append(rule(f"rerank_conf_below_{thr}",
        lambda x, t=thr: x["rerank_conf"] is None or x["rerank_conf"] < t,
        f"Flag when the reranker's stated confidence is missing or below {thr}."))
for thr in (0.3, 0.5):
    rules.append(rule(f"copilot_conf_below_{thr}",
        lambda x, t=thr: x["copilot_conf"] < t,
        f"Flag when the TF-IDF copilot's top-1 confidence is below {thr}."))
rules.append(rule("disagree_or_unparseable",
    lambda x: x["unparseable"] or d8(x["rerank"]["codes"][0] if x["rerank"]["codes"] else "") != d8(x["copilot"]["codes"][0] if x["copilot"]["codes"] else ""),
    "Flag on top-1 disagreement or unparseable reply."))

# Agreement stats
agree = [x for x in cases if d8(x["rerank"]["codes"][0]) == d8(x["copilot"]["codes"][0])]
dis = [x for x in cases if x not in agree]
top1_overlap = {
    "both_correct": sum(hit(x["truth"], x["rerank"]["codes"], 8, 1) and hit(x["truth"], x["copilot"]["codes"], 8, 1) for x in cases),
    "rerank_only": sum(hit(x["truth"], x["rerank"]["codes"], 8, 1) and not hit(x["truth"], x["copilot"]["codes"], 8, 1) for x in cases),
    "copilot_only": sum(not hit(x["truth"], x["rerank"]["codes"], 8, 1) and hit(x["truth"], x["copilot"]["codes"], 8, 1) for x in cases),
    "neither": sum(not hit(x["truth"], x["rerank"]["codes"], 8, 1) and not hit(x["truth"], x["copilot"]["codes"], 8, 1) for x in cases),
}
# On disagreements, who was right
dis_stats = {
    "n": len(dis),
    "rerank_top1_correct": sum(hit(x["truth"], x["rerank"]["codes"], 8, 1) for x in dis),
    "copilot_top1_correct": sum(hit(x["truth"], x["copilot"]["codes"], 8, 1) for x in dis),
    "truth_in_rerank_top3": sum(hit(x["truth"], x["rerank"]["codes"], 8, 3) for x in dis),
    "truth_in_union_of_both_top3": sum(hit(x["truth"], x["rerank"]["codes"] + x["copilot"]["codes"], 8, 6) for x in dis),
}
# confidence calibration of reranker
conf_pairs = [(x["rerank_conf"], hit(x["truth"], x["rerank"]["codes"], 8, 1)) for x in cases if x["rerank_conf"] is not None]
bands = []
for lo, hi in [(0, .5), (.5, .7), (.7, .8), (.8, .9), (.9, .95), (.95, 1.01)]:
    g = [ok for c, ok in conf_pairs if lo <= c < hi]
    bands.append({"range": f"{lo}-{hi}", "n": len(g), "correct": int(sum(g)), "accuracy": round(sum(g)/len(g), 4) if g else None})

# retrieval ceiling: truth among candidate codes? not stored; skip.

res = {
    "n_cases": len(cases),
    "status": "exploratory: review rules were chosen and compared on the same 494 test letters",
    "level": "8-digit",
    "source_cache": "eval/cache/rerank_gemini_gemini-3.5-flash-lite.jsonl",
    "reproduce": "python eval/analyze_rerank.py",
    "output_file": "outputs/rerank_review_rules_gemini-3.5-flash-lite.json",
    "validation": val,
    "top1_8_overlap_rerank_vs_copilot": top1_overlap,
    "top1_agreement_letters": len(agree),
    "disagreements": dis_stats,
    "rerank_confidence_bands": bands,
    "review_rules": rules,
}
OUT.write_text(json.dumps(res, indent=2) + "\n")
print(json.dumps(res, indent=2))
