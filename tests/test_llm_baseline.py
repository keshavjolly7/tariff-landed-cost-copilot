"""Offline tests for eval/run_llm_baseline.py: scoring, parsing and split. No API calls."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("run_llm_baseline", Path(__file__).resolve().parents[1] / "eval" / "run_llm_baseline.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_hit_levels():
    truth = "6110.20.2069"
    assert mod.hit(truth, ["6110.20.20"], 8, 1)
    assert not mod.hit(truth, ["6110.20.10"], 8, 1)
    assert mod.hit(truth, ["6110.20.10"], 6, 1)
    assert mod.hit(truth, ["6110.30.00"], 4, 1)
    assert mod.hit(truth, ["6110.30.00", "6110.19.00", "6110.20.20"], 8, 3)
    assert not mod.hit(truth, ["6110.30.00", "6110.19.00", "6110.20.20"], 8, 2)
    assert not mod.hit(truth, ["6110"], 8, 3)          # too short to count
    assert not mod.hit("", ["6110.20.20"], 8, 1)


def test_parse_answer():
    assert mod.parse_answer('{"codes": ["1.0"], "confidence": 0.7}')["confidence"] == 0.7
    assert mod.parse_answer('```json\n{"codes": ["6110.20.20"], "confidence": 85}\n```')["confidence"] == 0.85
    assert mod.parse_answer("not json") is None


def test_validity_counts_invented_codes():
    valid = {8: {"61102020"}, 6: {"611020"}, 4: {"6110"}}
    cases = [{"llm": {"codes": ["6110.20.20", "6110.20.99", "9999.99.99"]}}]
    v = mod.validity(cases, "llm", valid)
    assert v["codes_returned"] == 3 and v["invalid_8digit"] == 2
    assert v["invalid_6digit_prefix"] == 1 and v["invalid_4digit_prefix"] == 1
    assert v["top1_invalid_8digit"] == 0


def test_calibration_auroc_and_bands():
    cal = mod.calibration([(0.9, True), (0.8, True), (0.2, False), (0.1, False)])
    assert cal["auroc"] == 1.0
    assert [b["n"] for b in cal["bands"]] == [2, 0, 0, 2]


def test_subset_is_fixed_by_seed():
    rows = [{"ruling_number": f"N{i}"} for i in range(50)]
    a = mod.pick_subset(rows, 10, 42)
    b = mod.pick_subset(list(reversed(rows)), 10, 42)
    assert {r["ruling_number"] for r in a} == {r["ruling_number"] for r in b} and len(a) == 10


def test_mcnemar_exact():
    assert mod.mcnemar_exact(0, 0) == 1.0
    assert mod.mcnemar_exact(5, 5) == 1.0
    assert abs(mod.mcnemar_exact(0, 10) - 2 / 1024) < 1e-12
