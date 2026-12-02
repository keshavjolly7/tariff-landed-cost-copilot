# Assumptions and limits (Phase 1)

- Tariff rates are the official USITC HTS export loaded on this machine (see `data/raw/hts/manifest.json`). They do not include Section 301, Section 232, IEEPA/reciprocal, or AD/CVD duties.
- 10-digit statistical suffixes with a blank rate inherit the 8-digit parent rate. Narrative rates are not converted into a made-up percent; the calculator returns "needs review".
- For Mexico and Canada, a preferential rate is used only when the Special column includes the USMCA symbol **S**. Symbol **S+** (country- or quota-specific) is not guessed. Preferential treatment assumes the goods meet USMCA rules of origin; the app does not check origin.
- Freight, insurance, and other fees are user inputs. The app will not invent them. Statutory fees such as the merchandise processing fee are not auto-computed in Phase 1.
- Classification suggestions come from TF-IDF retrieval over New York CBP classification rulings issued in 2026 (training split: letters dated before 1 July 2026). They are suggestions, not binding rulings.
- The accuracy test uses only "clean single" letters: one tariff number in the header that agrees with the holding, and a query text with every HTS code removed. Multi-item letters and header/holding disagreements are excluded.
- Entered value is treated as the customs value on which ad valorem duty is calculated. Currency is US dollars.
- This tool is decision support, not legal or customs advice.
