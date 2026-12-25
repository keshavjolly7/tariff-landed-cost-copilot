# Retrieval-plus-LLM reranker: 494-letter evaluation

The reranker (`src/classify/rerank.py`) takes the TF-IDF classifier's retrieved rulings and HTS article lines, asks an LLM to pick the best 3 eight-digit codes from that candidate list with ruling citations, then drops any code that is not in the official HTS snapshot or not in the candidate list, and any citation that was not retrieved. If fewer than 3 codes survive, it fills from the TF-IDF retrieval order.

**This is a suggestion tool that needs human review, not automated classification.** Even the best result below is wrong on the first suggestion about 37% of the time.

The live Streamlit app does not call the reranker. It still uses the no-key TF-IDF classifier.

## Protocol

- Same split as the rest of the repo: the model is built from rulings dated before **2026-07-01**, and scoring is on the **494** single-code letters dated **2026-07-01 to 2026-10-09**. Tariff codes, headings, chapters and ruling numbers are removed from the test text.
- Model: **gemini-3.5-flash-lite**, temperature 0, prompt version `rerank-v1`. All 494 letters have a cached reply.
- "TF-IDF" below is the app's current no-key classifier. "Plain Gemini" is the same model asked directly, with no retrieval (`outputs/llm_baseline_gemini-3.5-flash-lite.json`).
- Intervals are 95% Wilson intervals. Paired comparisons use the exact McNemar test, and the gap interval is a paired bootstrap (2,000 resamples, seed 20261224).

## Results (n = 494)

| Level | Metric | Reranker | TF-IDF | Plain Gemini |
|---|---|---:|---:|---:|
| 8-digit | top-1 | **63.4%** (313/494; 59.0–67.5) | 45.3% (224/494; 41.0–49.8) | 39.3% (194/494; 35.1–43.6) |
| 8-digit | top-3 | **72.1%** (356/494; 68.0–75.8) | 63.2% (312/494; 58.8–67.3) | 57.1% (282/494; 52.7–61.4) |
| 6-digit | top-1 | **68.4%** (338/494; 64.2–72.4) | 49.6% (245/494; 45.2–54.0) | 52.4% (259/494; 48.0–56.8) |
| 6-digit | top-3 | **76.9%** (380/494; 73.0–80.4) | 67.2% (332/494; 63.0–71.2) | 72.7% (359/494; 68.6–76.4) |
| 4-digit | top-1 | **76.9%** (380/494; 73.0–80.4) | 60.7% (300/494; 56.4–64.9) | 68.8% (340/494; 64.6–72.8) |
| 4-digit | top-3 | 84.4% (417/494; 81.0–87.3) | 75.7% (374/494; 71.7–79.3) | **85.0%** (420/494; 81.6–87.9) |

Source: `outputs/rerank_eval_gemini_gemini-3.5-flash-lite.json`.

## Paired tests

| Comparison | Level | Reranker only right | Other only right | Gap (points) | Bootstrap 95% CI | McNemar exact p |
|---|---|---:|---:|---:|---|---:|
| vs TF-IDF | 8-digit top-1 | 102 | 13 | +18.0 | 14.0 to 22.1 | 2.7e-18 |
| vs TF-IDF | 8-digit top-3 | 52 | 8 | +8.9 | 6.1 to 11.9 | 5.2e-09 |
| vs TF-IDF | 6-digit top-1 | 107 | 14 | +18.8 | 15.0 to 22.9 | 6.5e-19 |
| vs TF-IDF | 6-digit top-3 | 55 | 7 | +9.7 | 6.7 to 12.8 | 2.4e-10 |
| vs TF-IDF | 4-digit top-1 | 96 | 16 | +16.2 | 12.2 to 20.0 | 4.4e-15 |
| vs TF-IDF | 4-digit top-3 | 48 | 5 | +8.7 | 5.9 to 11.5 | 7.1e-10 |
| vs plain Gemini | 8-digit top-1 | 171 | 52 | +24.1 | 18.4 to 30.0 | 5.3e-16 |
| vs plain Gemini | 8-digit top-3 | 138 | 64 | +15.0 | 9.3 to 20.2 | 2.1e-07 |
| vs plain Gemini | 6-digit top-1 | 140 | 61 | +16.0 | 10.7 to 21.5 | 2.5e-08 |
| vs plain Gemini | 6-digit top-3 | 90 | 69 | +4.3 | −0.6 to 9.1 | 0.11 (not significant) |
| vs plain Gemini | 4-digit top-1 | 90 | 50 | +8.1 | 3.2 to 12.8 | 0.0009 |
| vs plain Gemini | 4-digit top-3 | 48 | 51 | −0.6 | −4.5 to 3.4 | 0.84 (no gain) |

The output JSON stores p-values rounded to 6 decimals, so the smallest ones show as `0.0`. The exact values above come from the same `mcnemar_exact` function applied to the "only right" counts in that file.

**Honest reading.** The reranker beats both baselines at 8-digit top-1 and top-3, and the gains are large. At coarser levels the picture is weaker: against plain Gemini, the 6-digit top-3 gain is not significant, and at 4-digit top-3 plain Gemini is slightly ahead (420 vs 417), with no significant difference.

## Invalid codes

| Method | Codes returned (up to 3 per letter) | Not a real 8-digit HTS code |
|---|---:|---:|
| Reranker (after validation) | 1,482 | **0** (0.0%) |
| Plain Gemini | 1,482 | 296 (20.0%) |
| TF-IDF | 1,482 | 40 (2.7%) |

Before validation, the LLM made 1,462 suggestions across the 494 letters. None was outside the official HTS snapshot, none was outside the candidate list, and none was a duplicate (`validation` in the review-rules file). The 1,482 returned codes include codes filled in from TF-IDF retrieval where the LLM gave fewer than 3 usable codes. Sources: `validity_rerank` in the reranker output, `validity_llm` and `validity_copilot` in `outputs/llm_baseline_gemini-3.5-flash-lite.json`.

## What validation did

From `outputs/rerank_review_rules_gemini-3.5-flash-lite.json`, n = 494 letters:

- 6 replies could not be parsed, and on those 6 letters the top-1 came from TF-IDF retrieval fallback. 7 letters had at least one fallback fill.
- 0 provider errors.
- 0 citations dropped as not retrieved.
- The LLM suggested a Chapter 99 code (extra-duty headings, not classification codes) 18 times, and all 18 stayed in the returned top 3, because those headings are in the HTS snapshot and were in the candidate list. They can never match a letter's classification code, so they use up a suggestion slot. This is a small weakness worth fixing later.

## Human-review rule (EXPLORATORY)

**Exploratory:** the rules below were compared on the same 494 test letters they are reported on. None was fixed in advance on separate data, so treat these as hypotheses to check on new letters, not as validated performance.

Rule shown in the reranker output: **needs human review when the reranker's top-1 differs from the TF-IDF top-1.** `RetrievalReranker.suggest()` now returns `needs_human_review`, `tfidf_top1` and `review_reasons`. The live app does not call the reranker, so the app's screens do not change.

| Group | Letters | Share of 494 | Reranker 8-digit top-1 correct | 95% Wilson |
|---|---:|---:|---:|---|
| Top-1 agrees (auto-accept candidate) | 284 | 57.5% | 211 (74.3%) | 68.9–79.0 |
| Top-1 disagrees (needs human review) | 210 | 42.5% | 102 (48.6%) | 41.9–55.3 |

On the 210 disagreements, the TF-IDF top-1 was right only 13 times (6.2%), and the right code was in the reranker's top 3 on 130 (61.9%).

Even when the two agree, about 1 in 4 first suggestions is still wrong (74.3% correct). Agreement is a reason to look less hard, not a reason to skip review.

Other rules tried on the same letters, for reference only:

| Rule (flag when...) | Auto-accepted | Reranker 8-digit top-1 on accepted |
|---|---:|---:|
| reply unparseable or top-1 from fallback | 488 (98.8%) | 310 (63.5%; 59.2–67.7) |
| reranker confidence missing or < 0.7 | 425 (86.0%) | 294 (69.2%; 64.6–73.4) |
| reranker confidence missing or < 0.8 | 412 (83.4%) | 286 (69.4%; 64.8–73.7) |
| reranker confidence missing or < 0.9 | 181 (36.6%) | 156 (86.2%; 80.4–90.5) |
| disagreement or unparseable reply | 278 (56.3%) | 208 (74.8%; 69.4–79.6) |

The reranker's own stated confidence is not well calibrated in the middle: letters with stated confidence 0.8–0.9 were right 130 of 231 times (56.3%), while 0.7–0.8 was right 8 of 13. Letters with stated confidence of at least 0.95 were right 106 of 113 times (93.8%). That band was noticed after looking at the test results, so it is post-hoc and would need validation on new letters before anyone relies on it.

## Reproduce

No API key is needed to re-score, because the 494 raw replies are stored in the repo:

```bash
python eval/run_rerank_eval.py --score-only --provider gemini
python eval/analyze_rerank.py
```

The first command rewrites `outputs/rerank_eval_gemini_gemini-3.5-flash-lite.json` and `outputs/rerank_eval_status.json` (only the `scored_on` timestamp changes). The second writes `outputs/rerank_review_rules_gemini-3.5-flash-lite.json`.

To ask the model again, set `COPILOT_API_KEY` (Gemini) or `ANTHROPIC_API_KEY` and run `python eval/run_rerank_eval.py --provider gemini` without `--score-only`. It only requests letters missing from the cache. A new model run can give slightly different answers.

Files:

- `eval/cache/rerank_gemini_gemini-3.5-flash-lite.jsonl`: the 494 raw reranker replies
- `eval/cache/gemini-3.5-flash-lite.jsonl`: the 494 plain-Gemini replies
- `outputs/rerank_eval_gemini_gemini-3.5-flash-lite.json`: accuracy, intervals, validity, paired tests
- `outputs/rerank_review_rules_gemini-3.5-flash-lite.json`: validation counts, agreement, confidence bands, review rules

## Limits

- One model, one run, one time split of CBP New York rulings. Results may differ with another model, prompt or period.
- 63.4% top-1 means the first suggestion is wrong for more than a third of letters.
- The test letters are single-code rulings. Real entries can involve sets, parts and legal notes that these letters do not cover.
- Not customs or legal advice.
