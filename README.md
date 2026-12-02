# Tariff & Landed-Cost Copilot

A free, no-API-key app for a US buyer who needs a first look at **how a part might be classified** and **what the official base duty would be** from China, Mexico or Canada.

It is **decision support, not customs or legal advice**. The banner is a real photograph of the container yard at the Port of Long Beach / Los Angeles, taken on 2 November 2006 by Charles Csavossy of U.S. Customs and Border Protection. It is a U.S. government work and is in the public domain (17 U.S.C. § 105). The cropped file is bundled in `assets/hero-port.jpg` and loaded locally; the app does not fetch images from the internet. Source: [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Port_of_Long_Beach,_California_-4.jpg). See `assets/PHOTO_CREDIT.txt`. The worksheet is styled like a customs entry summary (CBP Form 7501), but this is an unofficial tool and **not** a CBP form or a CBP, USITC, or U.S. government product. Codes are suggestions, each with the past CBP rulings behind it. Every duty dollar is calculated in code from the official tariff schedule, not by an AI.

![Result screen](docs/screenshots/02-classify-result.png)

## What it does

1. You type a part description (and, if you want, the entered value, freight, insurance and other fees).
2. The app finds similar past **CBP CROSS** New York classification rulings and suggests the **top 3 HTS codes**, with a confidence percentage and cited ruling numbers (each links to CBP).
3. For the top suggestion, **code** looks up the official **USITC** rate and estimates landed cost for China (general rate), Mexico and Canada (USMCA special rate when the schedule shows symbol S).
4. Freight, insurance and fees are **your inputs**. The app never invents them.
5. A **number check** blocks any explanation that uses a number, tariff code, date or ruling ID that the tools did not return.
6. Low-confidence answers (under 30%) are flagged "needs human review".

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

## Data

- **Rates:** U.S. International Trade Commission Harmonized Tariff Schedule, **2026 Revision 23**, effective **10 November 2026**. Official CSV export, US government work. See `data/raw/hts/manifest.json`.
- **Rulings:** U.S. Customs and Border Protection CROSS New York classification rulings, **18,977 letters issued 2017-01-04 to 2026-10-09**. **15,980** name one clear tariff code and are used by the app (1,872 / 2,212 / 2,058 / 1,537 / 1,205 / 1,239 / 1,159 / 1,396 / 1,948 / 1,354 for 2017 through 2026). Multi-item letters are set aside. Wording is CBP's; cite U.S. Customs and Border Protection. A sample was checked against the official CBP ruling API. See `data/README.md`.

## What it does not do

- It does **not** add Section 301, Section 232, IEEPA/reciprocal, or antidumping/countervailing duties. Those sit mainly in HTS Chapter 99 and Federal Register notices.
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

## Repository layout

- `src/tariff/` schedule loader and landed-cost calculator
- `src/classify/hybrid.py` the suggester; `src/classify/evaluate.py` the accuracy test; `src/classify/retrieve.py` the first-version method and the article-text baseline
- `src/copilot/` number check and plain-language explanation
- `src/data/parse_rulings.py` description and code extraction, with answer redaction
- `scripts/` downloaders, processing, accuracy run and the tuning experiments
- `app.py` Streamlit interface; `.streamlit/config.toml` hides the Deploy button
- `assets/hero-port.jpg` banner photograph; `assets/PHOTO_CREDIT.txt` source and licence; `assets/shipping-lanes.svg` the trade-lane diagram
- `docs/assumptions.md` limits a user should know; `docs/case-study.md` one-page summary

The git identity in this repository is a **placeholder** and must be changed before any push. Do not commit API keys (`.env` is gitignored). Nothing is published until the owner explicitly says so.
