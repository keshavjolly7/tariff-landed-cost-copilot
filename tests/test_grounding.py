from src.copilot.grounding import check, extract_hts, extract_numbers, extract_rulings

TOOL = {
    "suggestions": [{"hts": "8481.90.3000", "score": 0.42, "rulings": [{"ruling_number": "N365078"}]}],
    "duty": 68.0,
    "landed_cost": 1133.0,
    "effective_date": "2026-11-10",
}


def test_extractors():
    text = "See N365078: 8481.90.3000 at 6.8% equals $68.00 on 2026-11-10."
    assert "8481.90.3000" in extract_hts(text)
    assert any(r.endswith("365078") for r in extract_rulings(text))
    vals = {n["value"] for n in extract_numbers(text)}
    assert 6.8 in vals and 68.0 in vals


def test_allows_tool_numbers_and_citations():
    ans = "The nearest ruling is N365078, which used 8481.90.3000. Duty is $68.00. Effective 2026-11-10."
    result = check(ans, TOOL)
    assert result["ok"], result


def test_blocks_invented_percent_and_unknown_ruling():
    ans = "This will save 99% according to NY N999999."
    result = check(ans, TOOL)
    assert result["ok"] is False
    kinds = {o["type"] for o in result["offenders"]}
    assert "number" in kinds or "ruling" in kinds
