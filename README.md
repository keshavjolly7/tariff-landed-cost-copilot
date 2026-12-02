# Tariff & Landed-Cost Copilot (Phase 1)

A small app for a US buyer who needs a first look at **how a part might be classified** and **what the official base duty would be** from China, Mexico, or Canada.

It is **decision support, not customs or legal advice**. Codes are suggestions, with the past CBP rulings they came from. Every duty dollar is calculated in code from the official tariff schedule.

## What it does

1. You type a part description (and, if you want, entered value, freight, insurance, and other fees).
2. The app finds similar past **CBP CROSS** New York classification rulings and suggests the **top 3 HTS codes**, with a confidence score and cited ruling numbers.
3. For the top suggestion, **code** (not the AI) looks up the official **USITC** rate and estimates landed cost for China (general/Column 1 rate), Mexico, and Canada (USMCA special rate when the schedule shows symbol S).
4. Freight, insurance, and fees are **your inputs**. The app will not invent them.
5. A number check blocks any generated explanation that uses a figure, tariff code, or ruling ID that the tools did not return.

No API key is required. An optional LLM rewrite can be turned on later with an environment variable; it is off by default and still has to pass the number check.

## Measured result

The classifier is a TF-IDF nearest-neighbour vote over earlier rulings. It was trained on New York classification letters issued **5 January–30 June 2026** (801 clean single-code letters) and tested on letters issued **1 July–9 October 2026** (494 letters the model had not seen). The holding HTS code and the “TARIFF NO.” header were stripped out of every query so the test could not read the answer off the page.

| Method | Level | Top-1 | Top-3 | Correct / N |
|---|---|---:|---:|---|
| Ruling retrieval (this app) | 8-digit | **25.7%** | **36.6%** | 127 / 181 of 494 |
| Ruling retrieval (this app) | 10-digit | 18.8% | 29.6% | 93 / 146 of 494 |
| Official HTS article text (baseline) | 8-digit | 11.1% | 17.4% | 55 / 86 of 494 |
| Majority class (baseline) | 8-digit | 2.6% | 6.5% | 13 / 32 of 494 |

These figures come from `python scripts/run_accuracy.py` and are stored in `outputs/accuracy.json`. They are not estimates.

**Honest reading:** the app beats both simple baselines, so the rulings help. It is still wrong more often than it is right, even at 8-digit (the legal duty line). Treat the list as a shortlist with citations, not a final classification. That is why every suggestion is labelled as a suggestion, and why low agreement among neighbouring rulings shows up as a lower confidence score.

## What Phase 1 does not do

- It does **not** add Section 301, Section 232, IEEPA/reciprocal, or antidumping/countervailing duties. Those sit mainly in HTS Chapter 99 and Federal Register notices and are planned for a later phase.
- It does **not** check USMCA rules of origin. If a Mexico or Canada rate is preferential, the app says that qualification is assumed, not verified.
- It does **not** produce a legally binding classification. Only CBP can do that, for the requestor and the merchandise described in a ruling.

## Data

- **Rates:** U.S. International Trade Commission, Harmonized Tariff Schedule, **2026 Revision 23**, effective **10 November 2026**. Official CSV export, US government work. See `data/raw/hts/manifest.json`.
- **Rulings:** U.S. Customs and Border Protection CROSS letters. This build uses 1,565 New York classification rulings issued in 2026, of which **1,295** parsed as a clean single HTS code (one header code that agrees with the holding). Multi-item letters were set aside for the test. US government work; cite CBP.

Details of the data check are in `/workspace/projects/portfolio/project2-research/tariff-data-check.md`.

## How to run

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q
python scripts/run_accuracy.py
streamlit run app.py
```

Refresh the official tariff file with `python scripts/refresh_hts.py`. The last-refreshed date is shown in the app sidebar.

## Repository layout

- `src/tariff/` — schedule loader and landed-cost calculator
- `src/classify/` — retrieval suggester and the accuracy test
- `src/copilot/grounding.py` — number-and-citation check
- `src/data/parse_rulings.py` — description / HTS pair extraction
- `app.py` — Streamlit interface
- `docs/assumptions.md` — limits a user should know

The git identity in this repository is a **placeholder** and must be changed before any push. Do not commit API keys (`.env` is gitignored). Nothing is published until the owner explicitly says so.
