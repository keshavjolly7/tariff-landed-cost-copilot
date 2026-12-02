# Assumptions and limits

- Tariff rates are the official USITC HTS export loaded on this machine (see `data/raw/hts/manifest.json`). They do not include Section 301, Section 232, IEEPA/reciprocal, or AD/CVD duties.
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
