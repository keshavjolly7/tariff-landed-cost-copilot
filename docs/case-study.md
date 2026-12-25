# Case study: Tariff & Landed-Cost Copilot

**Problem.** Mid-size US buyers need a first look at tariff classification and duty by country of origin, including today's extra tariffs. Chat tools can guess a code, but they cannot show how often they are right on real CBP rulings, or add official rates in code.

**Approach.** Load the official USITC HTS (2026 Revision 23, effective 10 November 2026). Suggest codes from 15,980 CBP New York classification rulings (2017 to October 2026): similar rulings vote for a code, and a small bonus applies when the official HTS article text also matches. Every suggestion cites its rulings. Duty and landed cost are calculated in Python for China, Mexico, Canada, India and Vietnam, with extra duties (Section 232 metals, Section 301, Section 338) from a dated table where every rule links to its HTS Chapter 99 note or CBP CSMS message; anything the code cannot decide is flagged needs review. Freight and fees are user inputs. A number check blocks explanations that invent figures. No API key is required.

**Test.** Strict time split: model built from rulings before 2026-07-01, scored once on 494 later letters with every code, heading, chapter and ruling number removed. Settings were tuned on a separate earlier window.

**Result (n = 494):**

| | 8-digit top-1 / top-3 | 10-digit top-1 / top-3 |
|---|---:|---:|
| This app | **45.3% / 63.2%** | 35.6% / 48.2% |
| First version (2026 rulings only) | 25.9% / 36.6% | 19.0% / 30.0% |
| HTS article text only | 10.9% / 17.2% | 0.0% / 0.2% |
| Most common code | 2.6% / 5.1% | 2.6% / 2.8% |

Most of the improvement over the first version came from using 15,467 rulings instead of 801; the method changes added about 5 points. A second split (train before 2025, test 2025, not used for tuning) gave 45.2% / 62.4% at 8-digit. Confidence is informative: under 30% confidence the first suggestion was right 34% of the time, and above 50% it was right 28 of 28 times.

**Limits.** Wrong on the first suggestion more than half the time, so it is a cited shortlist with a "needs review" flag, not a classifier to trust blindly. Extra-duty rates are as of 24 December 2026 (polysilicon re-read that day; other rows last read 2 December 2026) and need updating as tariffs change; AD/CVD duties are not included. De minimis duty-free entry is suspended; the tool still does not compute processing fees. Not legal advice. A retrieval-plus-LLM reranker is in the repo and is not used by the live app. On the same 494 letters it raised 8-digit top-1 from 45.3% to 63.4% (313/494; 59.0–67.5; McNemar p = 2.7e-18 vs the TF-IDF classifier), which still means the first suggestion is wrong about 37% of the time, so it needs human review (`docs/reranker-eval.md`).

Source of the scores: `outputs/accuracy.json`, produced by `scripts/run_accuracy.py`.
