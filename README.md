# Tariff & Landed-Cost Copilot

![tests](https://github.com/keshavjolly7/tariff-landed-cost-copilot/actions/workflows/tests.yml/badge.svg)

**Problem.** A US buyer needs a first look at how a part might be classified and what duty it would pay from China, Mexico, Canada, India or Vietnam: the official USITC base duty plus the extra tariffs in force today (Section 232, Section 301, Section 338), each on its own line with its source.

**Measured result.** On **494** held-out CBP New York letters (n = 494), the no-API-key classifier is right on the first 8-digit suggestion **45.3%** of the time (224/494; 95% Wilson interval 41.0% to 49.8%) and has the right duty line in the top 3 **63.2%** of the time (312/494; 58.8% to 67.3%). Reproduce with `python scripts/run_accuracy.py`. Numbers are stored in `outputs/accuracy.json`. It is wrong more than half the time at the first suggestion, so the output is a cited shortlist, not a binding ruling.

**How to run.**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app.py
```

Plain `pytest -q` also works. GitHub runs the tests on every push with no API key. Windows steps are under [How to run](#how-to-run).

It is **decision support, not customs or legal advice**. The worksheet is styled like a customs entry summary (CBP Form 7501), but this is an unofficial tool and **not** a CBP form or a CBP, USITC, or U.S. government product. Codes are suggestions, each with the past CBP rulings behind it. Every duty dollar is calculated in code from the official tariff schedule, not by an AI.

![Steel fasteners result](docs/screenshots/05-steel-fasteners.png)

The screenshot is the built-in steel-fasteners example (carbon-steel bolt, HTS 7318.15.8066). Duty on $1,000 entered value, no freight or fees: China $835, Mexico $500, Canada $500, India $585, Vietnam $585. Those figures match the steel-fasteners paragraph in Extra duties.

## What it does

1. You type a part description (and, if you want, the entered value, freight, insurance and other fees).
2. The app finds similar past **CBP CROSS** New York classification rulings and suggests the **top 3 HTS codes**, with each code's share of the similar-ruling vote and cited ruling numbers (each links to CBP).
3. For the top suggestion, **code** looks up the official **USITC** rate and estimates landed cost for China, India and Vietnam (general rate), Mexico and Canada (USMCA special rate when the schedule shows symbol S).
4. **Code** then adds the extra duties from a dated, sourced table (`data/extra_duties/`): each one appears as a separate line under the base duty, with its Chapter 99 heading, rate and a link to the official source. Anything the app cannot decide from the code alone is marked **needs review** and is not added to the total.
5. Freight, insurance and fees are **your inputs**. The app never invents them.
6. A **number check** blocks any explanation or duty sheet that uses a number, tariff code, date or ruling ID that the tools did not return, and re-adds every duty sheet (base + extra lines = total duty; total duty + freight + insurance + fees = landed cost).
7. Low-confidence answers (under 30%) are flagged "needs human review".

## Measured result

Protocol: build the model only from rulings issued before **2026-07-01**, then test once on the **494** single-code letters issued **2026-07-01 to 2026-10-09**. Every tariff code, heading, chapter and ruling number is removed from the test text. Settings were chosen on a separate validation window (2026-01-01 to 2026-06-30), not on the test set.

| Method (494 test letters) | 8-digit top-1 | 8-digit top-3 | 10-digit top-1 | 10-digit top-3 |
|---|---:|---:|---:|---:|
| **This app: 2017+ rulings + HTS article text** | **45.3%** | **63.2%** | **35.6%** | **48.2%** |
| Ruling lookup only, same 2017+ rulings | 40.3% | 58.9% | 34.8% | 49.6% |
| This app's method, 2026 rulings only | 30.6% | 43.7% | 19.4% | 31.2% |
| First version (2026 rulings only) | 25.9% | 36.6% | 19.0% | 30.0% |
| Baseline: HTS article text only | 10.9% | 17.2% | 0.0% | 0.2% |
| Baseline: always the most common code | 2.6% | 5.1% | 2.6% | 2.8% |

The 95% range for this app's 8-digit top-1 is 41.0% to 49.8%. Differences smaller than about 2 points are noise at this size.

**Compared with the first version** (25.7% / 36.6% at 8-digit, as first published): the app is now right on the first suggestion 45.3% of the time instead of 25.7%, and the right duty line is in the top 3 for 63.2% instead of 36.6%.

**Where the gain came from.** Mostly from more data: the same lookup method goes from 25.9% to 40.3% top-1 just by using rulings from 2017 onward (15,467 letters instead of 801). The article-text bonus and the tuned voting add about 5 more points at the 8-digit level and no clear gain at the 10-digit level.

**Confidence is meaningful.** On the test letters, 8-digit top-1 was right 33.8% of the time when confidence was under 30% (373 letters), 75.3% at 30–50% (93), and 28 of 28 above 50%. On a second split not used for tuning (train before 2025, test the 1,948 letters from 2025) the same bands were right 28%, 76%, 96% and 100%. That second split gives 45.2% / 62.4% at 8-digit top-1 / top-3.

**Honest reading.** It is wrong more than half the time at the first suggestion, and about one in three times the correct duty line is not in the top 3. Use it as a cited shortlist, and let a broker or CBP confirm.

**A correction to the first version.** The first version's test text still contained a bare 4-digit heading in 46 of the 494 letters, which can hint at the answer. The new redaction removes those. Re-running the first version's method on the cleaned text gives 25.9% / 36.6%, essentially unchanged, so the leak did not inflate the old number. The table above uses the cleaned text for every row.

**What did not help (so it is not in the app).** Character n-grams (about +1 point, within noise, roughly 10 times slower), free local sentence embeddings (no gain), extra text cleaning (slightly worse), and the article-text bonus at the 10-digit level (worse).

All numbers come from `python scripts/run_accuracy.py` and are stored in `outputs/accuracy.json`. They are not estimates.

## Compared with a plain AI model (measured)

**The question:** "Why not just ask ChatGPT?" So I asked a plain AI model the same question the app answers, on the **same 494 held-out letters** (n = 494 in every row below), and scored both with the same rule.

**How the plain model was run.** `gemini-3.5-flash-lite` (Google), temperature 0, JSON output, no rulings, no HTS schedule, no retrieval. It sees exactly the text the app sees (the first 2,000 characters of the letter, tariff codes already removed) and returns its 3 best 8-digit codes plus a confidence. The exact prompt is `PROMPT` in `eval/run_llm_baseline.py` and is printed at the end of this section. Run on 7–8 December 2026; all 494 answers came back, none empty or unreadable.

**Scoring** is the repo's own: a hit means the true code is the first suggestion (top-1) or among the first three (top-3), at 8 digits (the level where the duty rate is set), or at 6 or 4 digits (the true and suggested codes are cut to that length). The app's 6- and 4-digit scores come from cutting its 8-digit suggestions, so the app was not tuned for them. Intervals are 95% Wilson intervals (`wilson()` in `src/classify/evaluate.py`).

| n = 494 letters | This app (rulings + HTS text) | Plain AI model | Baseline: HTS text matching | Where the numbers are |
|---|---|---|---|---|
| 8-digit, top-1 | **45.3%** (224/494; 41.0–49.8) | 39.3% (194/494; 35.1–43.6) | 10.9% (54/494; 8.5–14.0) | `outputs/llm_baseline_gemini-3.5-flash-lite.json` → `copilot`, `llm`, `text_baseline` → `top1_8` |
| 8-digit, top-3 | **63.2%** (312/494; 58.8–67.3) | 57.1% (282/494; 52.7–61.4) | 17.2% (85/494; 14.1–20.8) | same file → `top3_8` |
| 6-digit, top-1 | 49.6% (245/494; 45.2–54.0) | **52.4%** (259/494; 48.0–56.8) | 13.6% (67/494; 10.8–16.9) | same file → `top1_6` |
| 6-digit, top-3 | 67.2% (332/494; 62.9–71.2) | **72.7%** (359/494; 68.6–76.4) | 20.6% (102/494; 17.3–24.4) | same file → `top3_6` |
| 4-digit, top-1 | 60.7% (300/494; 56.4–64.9) | **68.8%** (340/494; 64.6–72.8) | 21.5% (106/494; 18.1–25.3) | same file → `top1_4` |
| 4-digit, top-3 | 75.7% (374/494; 71.7–79.3) | **85.0%** (420/494; 81.6–87.9) | 30.4% (150/494; 26.5–34.6) | same file → `top3_4` |

The app's 8-digit numbers equal the ones in the table above and in `outputs/accuracy.json`, so this run reproduces the earlier result.

### Is the gap bigger than noise?

Both systems were scored on the same letters, so the right test is paired: look only at the letters where exactly one of them is right (exact McNemar test, plus a bootstrap interval for the gap; `paired_tests_copilot_vs_llm` in the output file).

| Comparison (n = 494) | App right, AI wrong | AI right, app wrong | Gap, app minus AI (95% interval) | p-value |
|---|---:|---:|---|---:|
| 8-digit, top-1 | 120 | 90 | +6.1 points (+0.4 to +11.9) | 0.045 |
| 8-digit, top-3 | 121 | 91 | +6.1 points (+0.4 to +11.7) | 0.046 |
| 6-digit, top-1 | 102 | 116 | −2.8 points (−8.3 to +3.0) | 0.38 (no difference shown) |
| 6-digit, top-3 | 78 | 105 | −5.5 points (−10.5 to −0.4) | 0.054 |
| 4-digit, top-1 | 74 | 114 | −8.1 points (−13.6 to −2.6) | 0.004 |
| 4-digit, top-3 | 40 | 86 | −9.3 points (−13.8 to −5.1) | 0.00005 |

**Plain reading.**
- **At the exact 8-digit code, the app is ahead by about 6 points, but only just.** The p-value is 0.045 and the lower end of the gap interval is +0.4. I ran six comparisons, and with a correction for that the 8-digit gap would not clear the usual bar. Treat it as "probably modestly ahead", not "clearly better". The two systems are right on different letters (104 both, 120 app only, 90 AI only, 180 neither at top-1), so they complement each other.
- **At the heading level (4 digits), the plain AI model is better, and that is not noise.** It is ahead by 8 to 9 points. At 6 digits it is ahead on top-3 by 5.5 points (borderline) and level on top-1.
- **The plain AI model is a good guesser of the product family and a poor guesser of the exact line.** The app wins on the exact line only by retrieving CBP's past rulings for similar goods.

### What the plain model gets wrong that the app does not

| n = 494 | This app | Plain AI model |
|---|---|---|
| Suggested codes that do not exist in the official HTS schedule (Rev. 23, 8-digit level), all 1,482 suggestions | 40 (2.7%; 2.0–3.7) | **296 (20.0%; 18.0–22.1)** |
| First suggestion does not exist in the schedule | 11 (2.2%; 1.2–3.9) | **65 (13.2%; 10.5–16.4)** |
| Stated confidence vs. actual first-suggestion accuracy | 45.3% right; 28 of 28 right when confidence is over 50% (95% interval 87.9–100%) | 39.3% right, but it said 70% or more on 447 of 494 letters (mean stated confidence 82%) and was right on 191 of them (42.7%) |
| Does the stated confidence rank right above wrong answers? (AUROC, 0.5 = no better than a coin) | 0.78 | 0.64 |

The app's confidence is usable for triage: the over-50% group is a small sample (28 letters) so "28 of 28" shows the group is very likely above about 88% right, not that it is perfect. The plain model's confidence is not: it sounds sure almost all the time. A code that exists is not necessarily correct, but a code that does not exist can never be right. (The real code of 99.8% of the test letters is in the schedule snapshot, so the check is fair.) Numbers: `validity_llm`, `validity_copilot`, `calibration_llm`, `calibration_copilot`, `same_coverage_as_copilot_over_50pct`.

### Real cases from the output file (`examples` in the JSON; first by ruling number or highest stated confidence, not hand-picked)

- **The plain model invented a code (N357024, food-industry emulsifier from India).** True code 3824.99.4190. The plain model's first suggestion was **3824.99.92**, stated confidence 0.85. That line does not exist in the HTS. The app's first suggestion was **3824.99.41**, which is correct at 8 digits (confidence 8.9%, so it was flagged for review). 65 letters had an invented first suggestion.
- **Confidently wrong, and the app was right (N363922, mobility scooter from China).** True code 8703.90.0100. The plain model said **8713.90.00** (also 8713.10.00 and 8703.10.50) at confidence 0.95; none of its three matches at 8 digits. The app said **8703.90.01** at 54.7%. This pattern (plain model at 0.9 or more, none of its 3 codes right, app's first suggestion right) happened on 10 letters.
- **The plain model beat the app (N358837, sodium lauroyl isethionate from India).** True code 2915.90.5050. The plain model's first suggestion **2915.90.50** is correct at 8 digits. The app's three suggestions (9903.01.16, 2836.30.00, 2924.29.71) all missed, and the first is a Chapter 99 surcharge heading, not a product classification, which is a real weakness of the app. On a further 55 letters, the plain model's first suggestion was right and none of the app's top 3 were.

### What this means for a customs or trade-compliance team

A general AI model is a fair first guess for which part of the tariff schedule a product belongs in, but about one in five of its exact codes does not exist, and it sounds equally sure when it is wrong. This app is only modestly better at the exact code, but it shows the past CBP rulings behind each suggestion, rarely suggests a code that is not in the schedule (2.7% of suggestions versus 20.0%), and its confidence tells you which answers need a person's attention. Neither replaces a customs broker or a CBP ruling; the sensible use is a cited shortlist that a person confirms.

### Limits of this comparison

- **One model, one prompt, one run.** `gemini-3.5-flash-lite` at temperature 0, prompt v1, each letter asked once. A larger model or a prompt with more guidance could do better, and I did not try either. I also planned a run of `gemini-3.5-flash` on 100 letters, but the free-tier quota the API reported for it was 20 requests a day, so it was not run; no number for it appears here.
- **n = 494 letters from one 3-month window (2026-07-01 to 2026-10-09).** Intervals above show the sampling noise. "28 of 28" is a small sample.
- **The test text is CBP ruling letters**, which describe the product in detail, not a short description a buyer would type. Both systems see the same text. Real short descriptions would probably be harder for both.
- **The plain model may have seen some CBP rulings in its training data** (they are public), and I cannot check which. That would favor the plain model. The test letters are dated after the app's training cutoff (2026-07-01); I do not know the plain model's training cutoff.
- **Invalid means "not in the HTS Revision 23 snapshot in `data/raw/hts/`."** A code retired or added by a later revision is judged against that snapshot.
- The 6- and 4-digit numbers for the app come from cutting its 8-digit suggestions (the three suggestions can repeat the same heading).

### Reproduce every number (no API calls, no key needed)

```bash
python -m pip install -r requirements.txt
python scripts/run_accuracy.py                                              # the app's own numbers -> outputs/accuracy.json
python eval/run_llm_baseline.py --model gemini-3.5-flash-lite --score-only  # rebuilds outputs/llm_baseline_gemini-3.5-flash-lite.json
```

The plain model's 494 raw answers are stored in `eval/cache/gemini-3.5-flash-lite.jsonl` (one line per letter, with timestamp, raw reply and token counts), so scoring never needs the API. Drop `--score-only` and set `COPILOT_API_KEY` to re-ask the model; it then asks only for letters missing from the cache. Tests: `python -m pytest -q` (`tests/test_llm_baseline.py` covers the scoring, McNemar and invalid-code logic).

**Exact prompt** (the letter text, cut to 2,000 characters, follows the last line):

```text
You are a customs classification assistant. Below is the text of a product description from a US customs ruling request. Give your three best guesses for the US Harmonized Tariff Schedule (HTSUS) 8-digit code, best guess first, written as XXXX.XX.XX. Then give your confidence, from 0 to 1, that your FIRST code is exactly right at the 8-digit level.
Reply with JSON only, in this form: {"codes": ["XXXX.XX.XX", "XXXX.XX.XX", "XXXX.XX.XX"], "confidence": 0.0}

Product description:
<letter text>
```

## Extra duties (rates as of 24 December 2026)

Most rates and scope come from the USITC HTS Chapter 99 U.S. notes (2026 Revision 23) and CBP CSMS messages, read on 2026-12-02. The Section 232 polysilicon row was re-read on 2026-12-24 from CBP CSMS #70580692 and Commerce notice 91 FR 79933. Other rows were not re-verified on that date. Nothing is taken from memory. Every rule in `data/extra_duties/extra_duties.csv` carries its Chapter 99 heading, rate, effective date, exemptions, stacking rule, source link and check date, and the app refuses to load a rule that is missing any of these.

| Program | Countries | Heading | Rate | How the app treats it |
|---|---|---|---|---|
| Section 232 steel, aluminum, copper | all five | 9903.82.02 / .09 / .10-.11 | 50%, 25%, or topped up to 15% | Added on the full value. Outside chapters 72, 73, 74 and 76 it applies only when the metal is 15% or more of the weight, so it is shown as needs review there. USMCA does not remove it. |
| Section 301 China, lists 1-4A | China | 9903.88.01 / .02 / .03 / .15 | 25%, 25%, 25%, 7.5% | Added. Partial-scope lines (9903.88.04, part of 4A) and product exclusions (9903.88.69 / .70, to 9 Jan 2027) are needs review. |
| Section 301 China, 2024 review | China | 9903.91.01-.11 | 25% to 100% | Replaces the list rate for the same product, not added on top. |
| Section 301 forced labor | China 12.5%, Vietnam 12.5%, India 10%, Mexico 10%, Canada 10% | 9903.05.31 / .84 / .44 / .55 / .29 | as shown | Added from 24 Jul 2026. Not charged on Section 232 metal goods, on goods listed in U.S. note 52(b), or on USMCA-free goods of Mexico or Canada. Note 52(c)/(e) partial exemptions are needs review. Challenged at the Court of International Trade; no injunction on the check date. |
| Section 338 Canada | Canada | 9903.03.12 / .13 / .14 | 50% | Added from 22 Aug 2026 for listed goods. USMCA does not remove it. |
| Other Section 232 (autos, trucks, wood, semiconductors, pharma, drones) | all five | 9903.94 / .74 / .76 / .79 / .04 / .08 | 10% to 100% | Flagged as needs review only; scope depends on product details and content rules. |
| Section 232 polysilicon | all five | 9903.45.40 / .43-.50 | 15% plus a minimum-import-price duty | In force from 4 Dec 2026. Flagged as needs review and not added: the MIP amount depends on quantity, value and the importer's certification. |
| IEEPA fentanyl and reciprocal | all five | 9903.01 / 9903.02 | not collected | Struck down by the Supreme Court (Learning Resources v. Trump, 20 Feb 2026); CBP stopped collecting for entries on or after 24 Feb 2026. Shown under "checked but not charged". |
| Section 122 surcharge | all five | 9903.03.01 | expired | Ran 24 Feb to 23 Jul 2026. |
| Proposed excess-capacity Section 301 | China, India, Vietnam | none yet | proposed | USTR proposal of 25 Nov 2026. Not in force, not added. |

**Example from the code: cotton knit hoodie, HTS 6110.20.2010, $1,000 entered value, no freight or fees.**

| Origin | Base duty | Extra duties | Total duty | Landed cost |
|---|---:|---|---:|---:|
| China | $165 (16.5%) | List 4A 7.5% $75 + forced labor 12.5% $125 | $365 | $1,365 |
| Mexico | Free (USMCA assumed) | forced labor not charged (USMCA) | $0 | $1,000 |
| Canada | Free (USMCA assumed) | Section 338 50% $500 (USMCA does not remove it) | $500 | $1,500 |
| India | $165 (16.5%) | forced labor 10% $100 | $265 | $1,265 |
| Vietnam | $165 (16.5%) | forced labor 12.5% $125 | $290 | $1,290 |

The table uses HTS 6110.20.2010 (base 16.5%) so the stacking is easy to check. The built-in cotton-sweater example classifies to 6110.20.2069, which has the same 16.5% base rate and the same extra-duty lines, so the dollar amounts match this table. An earlier hoodie screenshot used a man-made-fibre miss (6110.30.3059, base 32%) and is no longer shown.

A carbon-steel bolt (7318.15.8066, base 8.5%) from China pays Section 232 50% plus List 3 25% (the forced-labor tariff is not charged on 232 metal goods): $835 duty on $1,000. From Mexico or Canada it pays $500, from India or Vietnam $585. The screenshot at the top of this README is that steel-fasteners run.

### De minimis / Section 321

Duty-free de minimis treatment under 19 U.S.C. § 1321(a)(2)(C) (the Section 321 administrative exemption, historically $800) is suspended for goods of all countries. CBP CSMS #66065494 applied that suspension from 29 August 2025. CBP's 24 June 2026 rules indefinitely suspend duty-free de minimis for low-value shipments, including mail. This app never treated a shipment as duty-free because of value: it always applies the HTS rate and the extra-duty table to the entered value you type. Low-value commercial shipments now generally need a formal or informal entry and the same duty lines. The app still does not compute merchandise processing fees. Genuine gifts and traveler exemptions are outside this tool. This is not legal advice.

## Data

- **Rates:** U.S. International Trade Commission Harmonized Tariff Schedule, **2026 Revision 23**, effective **10 November 2026**. Official CSV export, US government work. See `data/raw/hts/manifest.json`.
- **Extra duties:** `data/extra_duties/extra_duties.csv` (40 rules, version 2026-12-24.1) and `scope_lists.csv` (14,462 HTS prefixes parsed from the Chapter 99 U.S. notes of Revision 23 by `scripts/build_extra_duty_lists.py`). Polysilicon prefixes live in `scope_lists_manual.csv`. `manifest.json` holds the as-of date shown in the app.
- **Rulings:** U.S. Customs and Border Protection CROSS New York classification rulings, **18,977 letters issued 2017-01-04 to 2026-10-09**. **15,980** name one clear tariff code and are used by the app (1,872 / 2,212 / 2,058 / 1,537 / 1,205 / 1,239 / 1,159 / 1,396 / 1,948 / 1,354 for 2017 through 2026). Multi-item letters are set aside. Wording is CBP's; cite U.S. Customs and Border Protection. A sample was checked against the official CBP ruling API. See `data/README.md`.

## What it does not do

- It does **not** add antidumping/countervailing duties, merchandise processing or harbor maintenance fees (enter them as other fees), or any tariff marked needs review. Those lines are shown with the reason, so a broker can decide.
- Extra-duty rates are only as current as the "Rates as of" date. Most rows were last read on 2 December 2026; the polysilicon row was re-read on 24 December 2026. Tariffs change often; check the linked CSMS message or Chapter 99 note before you rely on a figure.
- It does **not** treat low-value shipments as duty-free. De minimis / Section 321 duty-free entry is suspended; see the note above.
- Product-description exemptions (Section 301 exclusions, note 52(c)/(e), partial-list headings) and the 15% metal-weight test are not decided automatically.
- Countries other than the five above, and special programs other than USMCA, are not covered.
- It does **not** check USMCA rules of origin. If a Mexico or Canada rate is preferential, the app says qualification is assumed.
- It does **not** produce a binding classification. Only CBP can, for the requestor and the merchandise in a ruling.

## How to run

### Windows (Command Prompt or PowerShell)

1. Install Python 3.10 or newer from python.org (tick "Add python.exe to PATH").
2. Extract the zip, open a terminal in the extracted `tariff-landed-cost-copilot` folder, then:

```bat
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app.py
```

The browser opens at http://localhost:8501. The first start builds the ruling index and takes about 15 to 30 seconds.

- If PowerShell refuses to activate (script policy), use Command Prompt, or run `.venv\Scripts\activate.bat`, or run `Set-ExecutionPolicy -Scope Process RemoteSigned` first.
- If Streamlit asks for an email on first run, just press Enter.
- If `python` is not found, try `py -m venv .venv` and `py -m pip ...`.
- Windows Firewall may ask whether to allow Python. "Private networks" is enough; the app only needs localhost.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -q
python -m streamlit run app.py
```

`requirements-lock.txt` lists the exact versions this was built and tested with. `pyproject.toml` puts the repo root on `pythonpath`, so `pytest -q` can import `src`.

### Optional

- Re-run the accuracy test (takes several minutes): `python scripts/run_accuracy.py`
- Refresh the tariff file: `python scripts/refresh_hts.py` (needs internet).
- Rebuild the ruling table from CBP letters: `python scripts/download_rulings.py` (about 95 downloads, a few minutes, polite 2.5 s pauses), then `python scripts/build_processed.py`.

## Updating the extra-duty table

1. Download the current Chapter 99 PDF: https://hts.usitc.gov/reststop/file?release=currentRelease&filename=Chapter%2099
2. Convert it to text: `pdftotext -layout ch99.pdf ch99.txt` (poppler-utils).
3. Rebuild the product lists: `python scripts/build_extra_duty_lists.py ch99.txt`. It rewrites `data/extra_duties/scope_lists.csv` and `scope_lists_meta.json` and prints the count per list; a list that drops to zero is an error.
4. Read the new CBP CSMS messages and Chapter 99 notes, then edit the rows in `data/extra_duties/extra_duties.csv` (rate, heading, dates, status, source link, `checked_on`). Use `needs_review` when the official text does not settle a rule. Never fill a rate from memory.
5. Set `as_of` and bump `version` in `data/extra_duties/manifest.json`.
6. Run `python -m pytest -q`. The table loader refuses rules without a source link or rate, duplicate IDs and empty lists.

## Repository layout

- `src/tariff/` schedule loader, landed-cost calculator, and `extra_duties.py` (extra-duty lookup with stacking, USMCA handling and needs-review flags)
- `src/classify/hybrid.py` the suggester; `src/classify/evaluate.py` the accuracy test; `src/classify/retrieve.py` the first-version method and the article-text baseline
- `src/classify/rerank.py` retrieval-plus-LLM reranker (optional; not used by the no-key app); `src/classify/providers.py` Anthropic, Gemini and mock providers; `eval/run_rerank_eval.py` the 494-letter eval
- `src/copilot/` number check and plain-language explanation
- `src/data/parse_rulings.py` description and code extraction, with answer redaction
- `data/extra_duties/` the dated extra-duty table and product lists
- `eval/run_llm_baseline.py` plain-AI-model comparison; `eval/cache/` stored raw model answers; `outputs/llm_baseline_*.json` its measured results; `eval/analyze_rerank.py` and `docs/reranker-eval.md` the reranker review rules and full results
- `scripts/` downloaders, `build_extra_duty_lists.py`, processing, accuracy run and the tuning experiments
- `app.py` Streamlit interface; `.streamlit/config.toml` hides the Deploy button
- `assets/hero-port.jpg` banner photograph; `assets/PHOTO_CREDIT.txt` source and licence; `assets/shipping-lanes.svg` the trade-lane diagram
- `docs/assumptions.md` limits a user should know; `docs/case-study.md` one-page summary

Do not commit API keys (`.env` is gitignored).

## Retrieval-plus-LLM reranker

The live app still uses the word-level TF-IDF classifier above and needs no API key. A separate path, `src/classify/rerank.py`, retrieves the top TF-IDF rulings and HTS article lines, asks an LLM for the top 3 eight-digit codes with ruling citations, then drops any code that is not in the official HTS snapshot and any citation that was not retrieved. It was scored on the same 494 held-out letters with gemini-3.5-flash-lite at temperature 0.

| 8-digit, 494 test letters | Top-1 | Top-3 |
|---|---:|---:|
| **Reranker (TF-IDF retrieval + Gemini)** | **63.4%** (313/494; 95% CI 59.0–67.5) | **72.1%** (356/494; 68.0–75.8) |
| TF-IDF classifier (this app) | 45.3% (224/494; 41.0–49.8) | 63.2% (312/494; 58.8–67.3) |
| Plain Gemini, no retrieval | 39.3% (194/494; 35.1–43.6) | 57.1% (282/494; 52.7–61.4) |

Against TF-IDF, the top-1 gain is +18.0 points (exact McNemar p = 2.7e-18); against plain Gemini it is +24.1 points (p = 5.3e-16). The reranker returned no invalid codes, while plain Gemini invented 296 of its 1,482 suggestions (20.0%). At 4-digit top-3 there is no gain over plain Gemini (84.4% vs 85.0%, p = 0.84).

**It is still a suggestion tool that needs human review, not automated classification:** the first suggestion is wrong about 37% of the time. When the reranker and TF-IDF agree on the top code (57.5% of letters), that code was right 74.3% of the time, so about 1 in 4 is still wrong. That review rule was chosen on the test letters, so it is exploratory. Full tables, 6- and 4-digit results, paired tests and the review rules: [`docs/reranker-eval.md`](docs/reranker-eval.md).

Reproduce without an API key from the stored replies: `python eval/run_rerank_eval.py --score-only --provider gemini` and `python eval/analyze_rerank.py`. Results: `outputs/rerank_eval_gemini_gemini-3.5-flash-lite.json`.

## Photo credit

The banner is a real photograph of the container yard at the Port of Long Beach / Los Angeles, taken on 2 November 2006 by Charles Csavossy of U.S. Customs and Border Protection. It is a U.S. government work and is in the public domain (17 U.S.C. § 105). The cropped file is bundled in `assets/hero-port.jpg` and loaded locally; the app does not fetch images from the internet. Source: [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Port_of_Long_Beach,_California_-4.jpg). See `assets/PHOTO_CREDIT.txt`.

## Author
**Keshav Jolly** · [LinkedIn](https://www.linkedin.com/in/keshavjolly-builds-one/) · [GitHub](https://github.com/keshavjolly7)
