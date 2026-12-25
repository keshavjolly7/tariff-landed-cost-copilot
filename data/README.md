# Data

All primary data are U.S. government works. Cite the agency. Do not imply endorsement.

## USITC Harmonized Tariff Schedule

- File: `raw/hts/htsdata.csv`
- Official export: https://hts.usitc.gov/reststop/exportList?from=0100&to=9999&format=CSV&styles=false
- Manifest (`raw/hts/manifest.json`) records the revision, effective date, and when this copy was refreshed.
- Refresh: `python scripts/refresh_hts.py`

## Extra duties (as of 2026-12-24)

- Rules: `extra_duties/extra_duties.csv`, one row per rule with Chapter 99 heading, rate, basis, scope lists, effective and end dates, status, exemptions, stacking, source name and link, and check date.
- Product lists: `extra_duties/scope_lists.csv` (HTS prefixes per list, parsed from the HTS 2026 Revision 23 Chapter 99 U.S. notes by `scripts/build_extra_duty_lists.py`; counts and source hash in `scope_lists_meta.json`) and `extra_duties/scope_lists_manual.csv` (Section 232 polysilicon codes named in CBP CSMS #70580692 and 91 FR 79933; those Chapter 99 headings are not in the Revision 23 snapshot).
- Version and as-of date: `extra_duties/manifest.json`.
- Sources: USITC HTS Chapter 99 (https://hts.usitc.gov/reststop/file?release=currentRelease&filename=Chapter%2099) and CBP CSMS messages linked in each row. Update steps are in the main README.

## CBP CROSS rulings (New York classification, 2017-01-04 to 2026-10-09)

- Indexes: `raw/rulings/ny2017_2025_ids.json` (17,412 letters) and `raw/rulings/ny2026_ids.json` (1,565 letters): ruling numbers, dates, subjects. 18,977 in total.
- Processed table used by the app and the accuracy test: `processed/rulings_parsed.csv`. Each row is a description (with tariff codes, headings, chapters and ruling numbers redacted) plus the code from the holding.
  - `clean_single`: one header code that agrees with the holding (10,493 letters).
  - `clean_primary`: one non-Chapter-98/99 code plus Chapter 98/99 add-on lines (5,487 letters).
  - everything else (multi-item or disagreeing letters) is kept in the table but not used.
- Full letter texts (about 110 MB) are not stored in git or the zip. To rebuild: `python scripts/download_rulings.py`, then `python scripts/build_processed.py` (this reproduces the processed table byte for byte).

Where the text came from: U.S. Customs and Border Protection, CROSS, https://rulings.cbp.gov. CBP offers no bulk download and its search page blocks scripts, so the ruling numbers and full letter text were collected through the public AMCROSS export (amcross.us), at 200 letters per request with pauses. The letter text was compared with CBP's official ruling API on a sample and matched. The wording belongs to CBP and is public domain; AMCROSS's own software is not used or copied. Please keep the pauses if you re-run the download.
