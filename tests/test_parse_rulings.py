from src.data.parse_rulings import parse_ruling_text, redact_answer, HTS_RE

SAMPLE = """
U.S. Customs and Border Protection N365078 October 6, 2026 CLA-2-84:OT:RR:NC:N4:433
CATEGORY: Classification TARIFF NO.: 8481.90.3000 Jane Doe Company 1 Main Street
RE: The tariff classification of a valve stem from China
Dear Ms. Doe: In your letter dated September 1, 2026, you requested a tariff classification ruling.
The product at issue is a Gas Utility Bypass Valve Stem. The valve stem is primarily constructed of iron.
The applicable subheading for the valve stem will be 8481.90.3000, Harmonized Tariff Schedule of the United States (HTSUS), which provides for parts of valves. The general rate of duty will be 3.9 percent ad valorem.
Sincerely, A Director
"""

MULTI = SAMPLE.replace("TARIFF NO.: 8481.90.3000", "TARIFF NO.: 8414.51.9090, 8414.59.6560").replace(
    "will be 8481.90.3000", "will be 8414.51.9090 and 8414.59.6560"
)

EIGHT = SAMPLE.replace("will be 8481.90.3000", "will be 8481.90.30")


def test_clean_single_pair():
    row = parse_ruling_text("N365078", SAMPLE, ruling_date="2026-10-06")
    assert row["status"] == "clean_single"
    assert row["hts"] == "8481.90.3000"
    assert row["hts8"] == "8481.90.30"
    assert "valve stem" in row["subject"].lower() or "valve stem" in row["query"].lower()
    assert not row["answer_leaked"]
    assert "8481.90.3000" not in row["query"]
    assert "China" in row["origin"]


def test_query_does_not_contain_the_answer():
    row = parse_ruling_text("N365078", SAMPLE)
    assert not HTS_RE.search(row["query"])
    # holding and duty wording should be cut from merchandise
    assert "applicable subheading" not in row["merchandise"].lower()


def test_multi_code_is_not_clean_single():
    row = parse_ruling_text("N365200", MULTI)
    assert row["status"] == "multi"
    assert row["hts"] == ""


def test_eight_digit_holding_matches_ten_digit_header():
    row = parse_ruling_text("N365078", EIGHT)
    assert row["status"] == "clean_single"
    assert row["hts"] == "8481.90.3000"


def test_redact_strips_codes():
    assert "[code]" in redact_answer("classified in 8481.90.3000 HTSUS")
    assert not HTS_RE.search(redact_answer("classified in 8481.90.3000 HTSUS"))


def test_chapter99_addon_lines_do_not_make_it_multi():
    text = SAMPLE.replace("TARIFF NO.: 8481.90.3000", "TARIFF NO.: 8481.90.3000, 9903.88.03")
    row = parse_ruling_text("N365078", text)
    assert row["status"] == "clean_primary"
    assert row["hts"] == "8481.90.3000"
    assert not row["answer_leaked"]
