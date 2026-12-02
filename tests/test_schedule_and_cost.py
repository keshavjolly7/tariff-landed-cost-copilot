from src.tariff.landed_cost import compare_countries, duty_amount
from src.tariff.schedule import TariffSchedule, parse_rate_text


def test_parse_rate_kinds():
    assert parse_rate_text("Free").kind == "free"
    assert parse_rate_text("6.8%").ad_valorem == 0.068
    spec = parse_rate_text("1¢/kg")
    assert spec.kind == "specific" and abs(spec.amount - 0.01) < 1e-9 and spec.unit == "kg"
    comp = parse_rate_text("$1.104/kg + 14.9%")
    assert comp.kind == "compound" and comp.amount == 1.104 and abs(comp.ad_valorem - 0.149) < 1e-9
    other = parse_rate_text("See additional U.S. note 1")
    assert other.kind == "needs_review"


def test_schedule_lookup_and_inheritance():
    sch = TariffSchedule()
    # 6.8% general, special Free with many programs including S (from the live file).
    horses = sch.lookup("0101.30.00.00")
    assert horses["found"]
    assert horses["general"]["kind"] == "ad_valorem"
    assert abs(horses["general"]["ad_valorem"] - 0.068) < 1e-9
    assert horses["schedule"]["release_id"] == "2026HTSRev23"
    assert horses["schedule"]["effective_date"] == "2026-11-10"
    # 10-digit child of 0101.21.00 (Free) should inherit
    child = sch.lookup("0101.21.00.10")
    assert child["found"]
    assert child["general"]["kind"] == "free"
    assert child["inherited_from"]


def test_valve_stem_line_from_sample_ruling():
    sch = TariffSchedule()
    line = sch.lookup("8481.90.3000")
    assert line["found"]
    assert line["general"]["kind"] in {"ad_valorem", "free"}


def test_duty_and_landed_cost_three_countries():
    sch = TariffSchedule()
    # Use a known ad valorem line: 0101.30.00.00 at 6.8% general, Free (…S…)
    out = compare_countries(sch, "0101.30.00.00", entered_value=1000.0, freight=50, insurance=10, other_fees=5)
    assert out["found"]
    by = {c["origin"]: c for c in out["countries"]}
    assert by["CN"]["computable"]
    assert by["CN"]["duty"] == 68.0
    assert by["CN"]["landed_cost"] == 1000 + 68 + 50 + 10 + 5
    # Mexico/Canada should get Free if symbol S is on the special column.
    if by["MX"]["computable"] and by["MX"]["rate_kind"] == "free":
        assert by["MX"]["duty"] == 0.0
        assert by["MX"]["landed_cost"] == 1000 + 0 + 50 + 10 + 5
    assert "Section 301" in " ".join(out["exclusions"])


def test_specific_rate_needs_quantity():
    rate = parse_rate_text("1¢/kg")
    missing = duty_amount(rate, 1000, None)
    assert missing["ok"] is False
    ok = duty_amount(rate, 1000, 100)
    assert ok["ok"] and abs(ok["duty"] - 1.0) < 1e-9
