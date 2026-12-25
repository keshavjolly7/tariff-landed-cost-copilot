"""Extra-duty lookup, stacking, USMCA handling and needs-review behaviour."""
import csv
import shutil

import pytest

from src.copilot.explain import arithmetic_ok, sheet_claims
from src.copilot.grounding import check
from src.tariff.extra_duties import DATA_DIR, ExtraDuties, amount_for
from src.tariff.landed_cost import ALL_ORIGINS, compare_countries
from src.tariff.schedule import TariffSchedule

HOODIE = "6110.20.2010"   # men's cotton knit pullover, base 16.5%
BOLT = "7318.15.2065"     # steel bolts, base Free, Section 232 list + China List 3


@pytest.fixture(scope="module")
def table():
    return ExtraDuties()


@pytest.fixture(scope="module")
def schedule():
    return TariffSchedule()


def by_rule(result):
    return {ln["rule_id"]: ln for ln in result["lines"]}


def test_table_is_dated_and_sourced(table):
    assert table.as_of == "2026-12-24"
    for r in table.rules:
        assert r.source_url.startswith("https://"), r.rule_id
        if r.rule_id == "S232_POLYSILICON":
            assert r.checked_on == "2026-12-24"
            assert r.status == "needs_review"
            assert r.heading.startswith("9903.45.40")
            assert "70580692" in r.source_name
        else:
            assert r.checked_on == "2026-12-02", r.rule_id
    rates = {r.rule_id: r.rate_pct for r in table.rules}
    assert rates["FL301_CN"] == "12.5" and rates["FL301_VN"] == "12.5"
    assert rates["FL301_IN"] == "10" and rates["FL301_MX"] == "10" and rates["FL301_CA"] == "10"


def test_hoodie_china_stacks_list_4a_and_forced_labor(schedule):
    out = compare_countries(schedule, HOODIE, 1000.0, origins=ALL_ORIGINS, include_extra_duties=True)
    cn = {c["origin"]: c for c in out["countries"]}["CN"]
    lines = {ln["rule_id"]: ln for ln in cn["extra_lines"]}
    assert lines["CN301_L4A"]["status"] == "applies" and lines["CN301_L4A"]["amount"] == 75.0
    assert lines["FL301_CN"]["status"] == "applies" and lines["FL301_CN"]["amount"] == 125.0
    assert cn["base_duty"] == 165.0
    assert cn["extra_duty"] == 200.0
    assert cn["duty"] == 365.0 and cn["landed_cost"] == 1365.0
    assert out["rates_as_of"] == "2026-12-24"


def test_india_and_vietnam_use_column1_plus_their_rate(schedule):
    out = compare_countries(schedule, HOODIE, 1000.0, origins=ALL_ORIGINS, include_extra_duties=True)
    by = {c["origin"]: c for c in out["countries"]}
    assert by["IN"]["treatment"] == "general" and by["IN"]["base_duty"] == 165.0 and by["IN"]["extra_duty"] == 100.0
    assert by["VN"]["treatment"] == "general" and by["VN"]["base_duty"] == 165.0 and by["VN"]["extra_duty"] == 125.0


def test_section_232_metals_stack_with_china_list_but_switch_off_forced_labor(table):
    res = by_rule(table.lookup(BOLT, "CN"))
    assert res["S232_METAL_50"]["status"] == "applies"
    assert res["CN301_L3"]["status"] == "applies"
    assert res["FL301_CN"]["status"] == "not_charged"
    vn = by_rule(table.lookup(BOLT, "VN"))
    assert vn["S232_METAL_50"]["status"] == "applies" and vn["FL301_VN"]["status"] == "not_charged"


def test_bolt_landed_cost_with_extra_duties(schedule):
    out = compare_countries(schedule, BOLT, 1000.0, origins=ALL_ORIGINS, include_extra_duties=True)
    by = {c["origin"]: c for c in out["countries"]}
    assert by["CN"]["duty"] == 750.0          # 0% base + 50% Section 232 + 25% List 3
    assert by["MX"]["duty"] == 500.0          # USMCA does not remove Section 232
    assert by["CA"]["duty"] == 500.0
    assert all(c["arithmetic_ok"] for c in out["countries"])


def test_2024_review_rate_replaces_list_rate(table):
    res = table.lookup("8507.60.0010", "CN")
    applied_301 = [ln for ln in res["lines"] if ln["rule_id"].startswith("CN301") and ln["status"] == "applies"]
    assert len(applied_301) == 1
    assert applied_301[0]["rule_id"] == "CN301R_9903_91_06" and applied_301[0]["rate_pct"] == "25"


def test_usmca_exemption_for_forced_labor_duty(table):
    free = by_rule(table.lookup(HOODIE, "MX", usmca_free=True))
    assert free["FL301_MX"]["status"] == "not_charged" and "USMCA" in free["FL301_MX"]["reason"]
    not_qualifying = by_rule(table.lookup(HOODIE, "MX", usmca_free=False))
    assert not_qualifying["FL301_MX"]["status"] == "applies"
    assert amount_for(not_qualifying["FL301_MX"], 1000.0, 0.165)["amount"] == 100.0


def test_canada_section_338_is_not_removed_by_usmca(table):
    res = by_rule(table.lookup(HOODIE, "CA", usmca_free=True))
    assert res["CA338"]["status"] == "applies" and res["CA338"]["rate_pct"] == "50"
    assert res["FL301_CA"]["status"] == "not_charged"


def test_needs_review_lines_are_shown_but_not_added(schedule, table):
    res = table.lookup("8507.60.0010", "VN")
    flags = [ln for ln in res["lines"] if ln["status"] == "needs_review"]
    assert flags and res["coverage"] == "needs_review"
    out = compare_countries(schedule, "8507.60.0010", 1000.0, origins=ALL_ORIGINS, include_extra_duties=True)
    vn = {c["origin"]: c for c in out["countries"]}["VN"]
    assert all(ln["amount"] is None for ln in vn["extra_lines"] if ln["status"] == "needs_review")
    assert vn["extra_duty"] == 125.0           # only the forced-labor line is added
    assert out["coverage"] == "needs_review"


def test_metal_derivative_outside_metal_chapters_needs_review(table):
    code = next(p for p in table.lists["S232_METAL_25_STDER"] if p[:2] not in {"72", "73", "74", "76"} and len(p) == 8)
    res = by_rule(table.lookup(code, "IN"))
    assert res["S232_METAL_25"]["status"] == "needs_review"
    assert res["FL301_IN"]["status"] == "applies"   # 232 not confirmed, so the forced-labor duty stays


def test_total_cap_rule_tops_up_to_combined_rate():
    line = {"status": "applies", "rate": 0.15, "rate_basis": "total_cap"}
    assert amount_for(line, 1000.0, 0.05)["amount"] == 100.0
    assert amount_for(line, 1000.0, 0.20)["amount"] == 0.0
    assert amount_for(line, 1000.0, None)["ok"] is False


def test_ieepa_is_info_only(table):
    for c in ALL_ORIGINS:
        res = table.lookup(HOODIE, c, usmca_free=c in ("MX", "CA"))
        assert not any(ln["program"] == "IEEPA" for ln in res["lines"])
        assert any(i.get("program") == "IEEPA" and i["status"] == "info" for i in res["info"])


def test_polysilicon_is_flagged_only_on_or_after_its_start_date(table):
    before = table.lookup("2804.61.0000", "CN", as_of="2026-12-03")
    assert not any(ln["rule_id"] == "S232_POLYSILICON" for ln in before["lines"])
    after = table.lookup("2804.61.0000", "CN", as_of="2026-12-05")
    line = next(ln for ln in after["lines"] if ln["rule_id"] == "S232_POLYSILICON")
    assert line["status"] == "needs_review"
    assert line["heading"].startswith("9903.45.40")
    default = table.lookup("8541.43.0000", "VN")
    assert any(ln["rule_id"] == "S232_POLYSILICON" and ln["status"] == "needs_review" for ln in default["lines"])
    wafer = table.lookup("3818.00.0020", "IN")
    assert any(ln["rule_id"] == "S232_POLYSILICON" for ln in wafer["lines"])
    other_3818 = table.lookup("3818.00.0010", "IN")
    assert not any(ln["rule_id"] == "S232_POLYSILICON" for ln in other_3818["lines"])


def test_default_behaviour_is_unchanged(schedule):
    out = compare_countries(schedule, HOODIE, 1000.0)
    assert [c["origin"] for c in out["countries"]] == ["CN", "MX", "CA"]
    assert "base_duty" not in out["countries"][0] and "rates_as_of" not in out


def test_broken_table_is_refused(tmp_path):
    for f in DATA_DIR.iterdir():
        shutil.copy(f, tmp_path / f.name)
    path = tmp_path / "extra_duties.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    rows[0]["source_url"] = ""
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    with pytest.raises(ValueError):
        ExtraDuties(tmp_path)


def test_number_check_covers_extra_duty_figures(schedule):
    out = compare_countries(schedule, HOODIE, 1000.0, origins=ALL_ORIGINS, include_extra_duties=True)
    claims = sheet_claims(out)
    assert check(claims, {"landed_cost": out})["ok"]
    assert not check(claims.replace("12.5%", "13.5%"), {"landed_cost": out})["ok"]
    assert arithmetic_ok(out)
    out["countries"][0]["duty"] += 1
    assert not arithmetic_ok(out)


def test_app_file_compiles():
    """The Streamlit app must at least parse; tests do not import it."""
    import ast
    from pathlib import Path
    ast.parse((Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8"))
