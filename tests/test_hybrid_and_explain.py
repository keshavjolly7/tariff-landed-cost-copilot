from src.classify.hybrid import HybridClassifier, HybridConfig
from src.copilot.explain import explain
from src.copilot.grounding import check
from src.tariff.landed_cost import compare_countries
from src.tariff.schedule import TariffSchedule

RULINGS = [
    {"ruling_number": "N000001", "ruling_date": "2026-01-02", "hts": "7326.90.8688", "subject": "steel bracket", "query": "steel bracket for mounting shelves made of stamped iron", "source_url": "https://rulings.cbp.gov/ruling/N000001"},
    {"ruling_number": "N000002", "ruling_date": "2026-01-03", "hts": "7326.90.8688", "subject": "iron bracket", "query": "stamped iron bracket used to mount a shelf to a wall", "source_url": "https://rulings.cbp.gov/ruling/N000002"},
    {"ruling_number": "N000003", "ruling_date": "2026-01-04", "hts": "6109.10.0004", "subject": "cotton t-shirt", "query": "men's knit cotton t-shirt with short sleeves and a crew neck", "source_url": "https://rulings.cbp.gov/ruling/N000003"},
    {"ruling_number": "N000004", "ruling_date": "2026-01-05", "hts": "6109.10.0004", "subject": "cotton shirt", "query": "knit cotton shirt short sleeves crew neck for women", "source_url": "https://rulings.cbp.gov/ruling/N000004"},
]


def model():
    return HybridClassifier(HybridConfig(k=3, power=2.0, lam=0.0, lam10=0.0), catalog=[]).fit(RULINGS)


def test_hybrid_picks_matching_code_and_cites_rulings():
    out = model().suggest("iron bracket to mount a shelf", top_n=2)
    assert out["ok"]
    top = out["suggestions"][0]
    assert top["hts"] == "7326.90.8688"
    assert top["rulings"] and top["rulings"][0]["ruling_number"] in {"N000001", "N000002"}
    assert out["suggestions_8digit"][0]["hts"] == "7326.90.86"


def test_hybrid_empty_description():
    out = model().suggest("   ")
    assert out["ok"] is False and out["suggestions"] == []


def test_explanation_passes_number_check_and_is_multiline():
    schedule = TariffSchedule()
    pred = model().suggest("knit cotton shirt with short sleeves", top_n=2)
    code = pred["suggestions"][0]["hts"]
    costs = compare_countries(schedule, code, entered_value=1000.0)
    ex = explain(pred, costs)
    assert ex["guard"]["ok"], ex["guard"]
    assert ex["text"].count("\n") >= 4          # readable, not one paragraph
    assert "%" in ex["text"]                    # shown as a percentage, not 0.36


def test_number_check_blocks_a_made_up_number():
    tool = {"x": {"duty": 50.0}}
    assert check("Duty is $50.00.", tool)["ok"]
    assert not check("Duty is $75.00.", tool)["ok"]
