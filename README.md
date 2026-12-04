# Tariff & Landed-Cost Copilot

A free, no-API-key app for a US buyer who needs a first look at **how a part might be classified** and **what duty it would pay** from China, Mexico, Canada, India or Vietnam: the official base duty plus the extra tariffs in force today (Section 232, Section 301, Section 338), each shown on its own line with its source.

It is **decision support, not customs or legal advice**. The banner is a real photograph of the container yard at the Port of Long Beach / Los Angeles, taken on 2 November 2006 by Charles Csavossy of U.S. Customs and Border Protection. It is a U.S. government work and is in the public domain (17 U.S.C. § 105). The cropped file is bundled in `assets/hero-port.jpg` and loaded locally; the app does not fetch images from the internet. Source: [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Port_of_Long_Beach,_California_-4.jpg). See `assets/PHOTO_CREDIT.txt`. The worksheet is styled like a customs entry summary (CBP Form 7501), but this is an unofficial tool and **not** a CBP form or a CBP, USITC, or U.S. government product. Codes are suggestions, each with the past CBP rulings behind it. Every duty dollar is calculated in code from the official tariff schedule, not by an AI.

![Result screen](docs/screenshots/02-classify-result.png)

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

## Extra duties (rates as of 2 December 2026)

Rates and scope come only from the USITC HTS Chapter 99 U.S. notes (2026 Revision 23) and CBP CSMS messages, read on 2026-12-02. Nothing is taken from memory. Every rule in `data/extra_duties/extra_duties.csv` carries its Chapter 99 heading, rate, effective date, exemptions, stacking rule, source link and check date, and the app refuses to load a rule that is missing any of these.

| Program | Countries | Heading | Rate | How the app treats it |
|---|---|---|---|---|
| Section 232 steel, aluminum, copper | all five | 9903.82.02 / .09 / .10-.11 | 50%, 25%, or topped up to 15% | Added on the full value. Outside chapters 72, 73, 74 and 76 it applies only when the metal is 15% or more of the weight, so it is shown as needs review there. USMCA does not remove it. |
| Section 301 China, lists 1-4A | China | 9903.88.01 / .02 / .03 / .15 | 25%, 25%, 25%, 7.5% | Added. Partial-scope lines (9903.88.04, part of 4A) and product exclusions (9903.88.69 / .70, to 9 Jan 2027) are needs review. |
| Section 301 China, 2024 review | China | 9903.91.01-.11 | 25% to 100% | Replaces the list rate for the same product, not added on top. |
| Section 301 forced labor | China 12.5%, Vietnam 12.5%, India 10%, Mexico 10%, Canada 10% | 9903.05.31 / .84 / .44 / .55 / .29 | as shown | Added from 24 Jul 2026. Not charged on Section 232 metal goods, on goods listed in U.S. note 52(b), or on USMCA-free goods of Mexico or Canada. Note 52(c)/(e) partial exemptions are needs review. Challenged at the Court of International Trade; no injunction on the check date. |
| Section 338 Canada | Canada | 9903.03.12 / .13 / .14 | 50% | Added from 22 Aug 2026 for listed goods. USMCA does not remove it. |
| Other Section 232 (autos, trucks, wood, semiconductors, pharma, drones) | all five | 9903.94 / .74 / .76 / .79 / .04 / .08 | 10% to 100% | Flagged as needs review only; scope depends on product details and content rules. |
| Section 232 polysilicon | all five | not yet published | not yet published | Shown as upcoming (4 Dec 2026). |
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

The app's own top suggestion for the original hoodie description (men's knitted 100% cotton fleece hoodie) was 6110.30.3059 (man-made fibre, women's or girls', base 32%) at a 28.6% share of the similar-ruling vote, so it was flagged for human review. That is a real miss, and the built-in button is now a cotton sweater description the model does classify to a cotton line (6110.20.2069), also flagged for review at a low score. The table above uses the correct cotton line to show the stacking; the screenshot shows the earlier hoodie run: China $1,520, Mexico $1,000, Canada $1,500, India $1,420 and Vietnam $1,445.

![Steel fasteners example](docs/screenshots/05-steel-fasteners.png)

A carbon-steel bolt (7318.15.8066, base 8.5%) from China pays Section 232 50% plus List 3 25% (the forced-labor tariff is not charged on 232 metal goods): $835 duty on $1,000. From Mexico or Canada it pays $500, from India or Vietnam $585.

## Data

- **Rates:** U.S. International Trade Commission Harmonized Tariff Schedule, **2026 Revision 23**, effective **10 November 2026**. Official CSV export, US government work. See `data/raw/hts/manifest.json`.
- **Extra duties:** `data/extra_duties/extra_duties.csv` (40 rules, version 2026-12-02.1) and `scope_lists.csv` (14,462 HTS prefixes parsed from the Chapter 99 U.S. notes of Revision 23 by `scripts/build_extra_duty_lists.py`). `manifest.json` holds the as-of date shown in the app.
- **Rulings:** U.S. Customs and Border Protection CROSS New York classification rulings, **18,977 letters issued 2017-01-04 to 2026-10-09**. **15,980** name one clear tariff code and are used by the app (1,872 / 2,212 / 2,058 / 1,537 / 1,205 / 1,239 / 1,159 / 1,396 / 1,948 / 1,354 for 2017 through 2026). Multi-item letters are set aside. Wording is CBP's; cite U.S. Customs and Border Protection. A sample was checked against the official CBP ruling API. See `data/README.md`.

## What it does not do

- It does **not** add antidumping/countervailing duties, merchandise processing or harbor maintenance fees (enter them as other fees), or any tariff marked needs review. Those lines are shown with the reason, so a broker can decide.
- Extra-duty rates are only as current as the "Rates as of" date. Tariffs change often; check the linked CSMS message or Chapter 99 note before you rely on a figure.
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

`requirements-lock.txt` lists the exact versions this was built and tested with.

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
- `src/copilot/` number check and plain-language explanation
- `src/data/parse_rulings.py` description and code extraction, with answer redaction
- `data/extra_duties/` the dated extra-duty table and product lists
- `scripts/` downloaders, `build_extra_duty_lists.py`, processing, accuracy run and the tuning experiments
- `app.py` Streamlit interface; `.streamlit/config.toml` hides the Deploy button
- `assets/hero-port.jpg` banner photograph; `assets/PHOTO_CREDIT.txt` source and licence; `assets/shipping-lanes.svg` the trade-lane diagram
- `docs/assumptions.md` limits a user should know; `docs/case-study.md` one-page summary

Do not commit API keys (`.env` is gitignored).

## Author
**Keshav Jolly** · [LinkedIn](https://www.linkedin.com/in/keshav-jolly-94902b2b7/)
