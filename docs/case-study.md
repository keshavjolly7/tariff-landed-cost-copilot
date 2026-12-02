# Case study (Phase 1) — Tariff & Landed-Cost Copilot

**Problem.** Mid-size US buyers need a first look at tariff classification and base duty by country of origin. Chat tools can guess a code, but they cannot show how often they are right on real CBP rulings, or add official rates in code.

**Approach.** Load the official USITC HTS (2026 Revision 23, effective 10 November 2026). Suggest codes by TF-IDF retrieval over New York CBP classification rulings. Calculate duty and landed cost in Python. Freight and fees are user inputs. A number check blocks explanations that invent figures. No API key is required.

**Result (held-out letters dated 1 July–9 October 2026, n = 494):**

- 8-digit top-1 / top-3: **25.7% / 36.6%**, versus 11.1% / 17.4% using only official HTS article text, and 2.6% / 6.5% guessing the most common code.
- 10-digit top-1 / top-3: 18.8% / 29.6%.

**Limit.** The shortlist beats the baselines but is not accurate enough to use without review. Section 301, 232, IEEPA, and AD/CVD are not in this phase. Not legal advice.

Source of the scores: `outputs/accuracy.json`, produced by `scripts/run_accuracy.py`.
