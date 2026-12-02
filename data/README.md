# Data

All primary data are U.S. government works. Cite the agency. Do not imply endorsement.

## USITC Harmonized Tariff Schedule

- File: `raw/hts/htsdata.csv`
- Official export: https://hts.usitc.gov/reststop/exportList?from=0100&to=9999&format=CSV&styles=false
- Manifest (`raw/hts/manifest.json`) records the revision, effective date, and when this copy was refreshed.
- Refresh: `python scripts/refresh_hts.py`

## CBP CROSS rulings (New York classification, 2026)

- Index: `raw/rulings/ny2026_ids.json` (ruling numbers, dates, subjects).
- Processed pairs used by the app and the accuracy test: `processed/rulings_parsed.csv`.
  Each row is a description (with the answer redacted) and the holding HTS code.
- Full letter texts are not stored in git. To re-parse from the letters:
  `python scripts/download_rulings.py` then rebuild the processed file.

Source of the letters: U.S. Customs and Border Protection, Customs Rulings Online Search System,
https://rulings.cbp.gov. A public bulk listing was used to collect the 2026 New York classification
ruling numbers; wording is CBP's.
