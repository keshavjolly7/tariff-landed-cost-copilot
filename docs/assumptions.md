# Assumptions and limits

- Tariff rates are the official USITC HTS export loaded on this machine (see `data/raw/hts/manifest.json`). They do not include AD/CVD duties.
- Extra duties (Section 232 metals, Section 301 China lists and 2024 review, the Section 301 forced-labor action, Section 338 Canada) come from `data/extra_duties/extra_duties.csv`, dated 2026-12-02, with a source link per rule. They are read from the HTS Chapter 99 U.S. notes and CBP CSMS messages, never from memory.
- The 2024 review rates (9903.91) replace the China list rate for the same product; they are not added on top. This follows how USTR and CBP describe them ("increase from X to Y").
- Section 232 metal duty is charged on the full entered value. For goods outside chapters 72, 73, 74 and 76 it applies only if the metal is at least 15% of the weight, which the app cannot see, so those lines are "needs review" and not added.
- The forced-labor Section 301 duty is treated as not charged for USMCA-free goods of Mexico and Canada (U.S. note 52(g)/(h)) whenever the app assumes USMCA, for Section 232 metal goods (52(f)), and for codes wholly on the 52(b) list. Partial exemptions (52(c), 52(e)) are flagged.
- Section 301 product exclusions, partial-scope headings, other Section 232 programs and anything upcoming or proposed are flagged, not added. IEEPA tariffs are shown as not collected since 24 Feb 2026.
- India and Vietnam use the general (column 1) rate; no preference programs apply to them in this app.
- 10-digit statistical suffixes with a blank rate inherit the 8-digit parent rate. Narrative rates are not converted into a made-up percent; the calculator returns "needs review".
- For Mexico and Canada, a preferential rate is used only when the Special column includes the USMCA symbol **S**. Symbol **S+** (country- or quota-specific) is not guessed. Preferential treatment assumes the goods meet USMCA rules of origin; the app does not check origin.
- Freight, insurance, and other fees are user inputs. The app will not invent them. Statutory fees such as the merchandise processing fee are not auto-computed.
- Classification suggestions come from word-overlap retrieval over 15,980 CBP New York classification rulings (2017-01-04 to 2026-10-09), plus a small bonus when the official HTS article text also matches. They are suggestions, not binding rulings.
- Only letters that name one clear code are used: either one header code that agrees with the holding, or one non-Chapter-98/99 code plus Chapter 98/99 add-on lines. Multi-item letters are excluded from both the index and the test.
- Test text has every tariff code, heading, chapter and ruling-number reference removed. Two of the 494 test queries still contain a 4-digit heading by coincidence.
- The model settings were chosen on a validation window (train before 2026-01-01, validate 2026-01-01 to 2026-06-30). The 494 test letters were scored once, with those settings frozen.
- The live app indexes every usable ruling, including the 494 test letters. The published accuracy numbers exclude them.
- The 30% low-confidence flag was read off the test calibration table, then checked on a second split (train before 2025, test 2025) that was not used for tuning. It is a rule of thumb, not a guarantee.
- Entered value is treated as the customs value on which ad valorem duty is calculated. Currency is US dollars.
- This tool is decision support, not legal or customs advice.
