"""Mocked tests for the retrieval-plus-LLM reranker. No network and no real keys."""
import json

from src.classify.hybrid import HybridClassifier, HybridConfig
from src.classify.providers import AnthropicProvider, GeminiProvider, MockProvider, get_provider
from src.classify.rerank import RetrievalReranker, format_8, parse_rerank_answer
from src.tariff.schedule import TariffSchedule

RULINGS = [
    {"ruling_number": "N000001", "ruling_date": "2026-01-02", "hts": "7326.90.8688", "hts8": "7326.90.86",
     "subject": "steel bracket", "query": "steel bracket for mounting shelves made of stamped iron",
     "source_url": "https://rulings.cbp.gov/ruling/N000001"},
    {"ruling_number": "N000002", "ruling_date": "2026-01-03", "hts": "7326.90.8688", "hts8": "7326.90.86",
     "subject": "iron bracket", "query": "stamped iron bracket used to mount a shelf to a wall",
     "source_url": "https://rulings.cbp.gov/ruling/N000002"},
    {"ruling_number": "N000003", "ruling_date": "2026-01-04", "hts": "6109.10.0004", "hts8": "6109.10.00",
     "subject": "cotton t-shirt", "query": "men's knit cotton t-shirt with short sleeves and a crew neck",
     "source_url": "https://rulings.cbp.gov/ruling/N000003"},
    {"ruling_number": "N000004", "ruling_date": "2026-01-05", "hts": "6109.10.0004", "hts8": "6109.10.00",
     "subject": "cotton shirt", "query": "knit cotton shirt short sleeves crew neck for women",
     "source_url": "https://rulings.cbp.gov/ruling/N000004"},
]


def _hybrid():
    schedule = TariffSchedule()
    model = HybridClassifier(HybridConfig(k=4, power=2.0, lam=0.8, lam10=0.0), catalog=schedule.article_catalog(8))
    return model.fit(RULINGS), schedule


def test_parse_rerank_answer_accepts_json_and_fences():
    raw = '```json\n{"suggestions": [{"code": "7326.90.86", "rulings": ["N000001"]}], "confidence": 80}\n```'
    parsed = parse_rerank_answer(raw)
    assert parsed["suggestions"][0]["code"] == "7326.90.86"
    assert parsed["confidence"] == 0.8
    assert parse_rerank_answer("not json") is None


def test_format_8():
    assert format_8("7326.90.8688") == "7326.90.86"
    assert format_8("7326") is None


def test_reranker_keeps_valid_retrieved_codes_and_citations():
    hybrid, schedule = _hybrid()
    reply = json.dumps({
        "suggestions": [
            {"code": "7326.90.86", "rulings": ["N000001", "N999999"], "reason": "bracket"},
            {"code": "6109.10.00", "rulings": ["N000003"], "reason": "shirt"},
            {"code": "9999.99.99", "rulings": ["N000001"], "reason": "invented"},
        ],
        "confidence": 0.7,
    })
    provider = MockProvider(reply)
    out = RetrievalReranker(hybrid, schedule, provider, k_rulings=4, k_hts=5).suggest(
        "stamped iron bracket to mount a shelf"
    )
    assert out["ok"]
    assert out["codes"][0] == "7326.90.86"
    assert "9999.99.99" not in out["codes"]
    assert "9999.99.99" in (out["dropped_invalid"] + out["dropped_not_retrieved"])
    top = out["suggestions_8digit"][0]
    assert "N000001" in top["rulings"]
    assert "N999999" not in top["rulings"]
    assert "N999999" in out["dropped_citations"]
    assert all(len(c.replace(".", "")) == 8 for c in out["codes"])
    assert provider.prompts and "Candidate 8-digit codes" in provider.prompts[0]


def test_invalid_llm_codes_are_replaced_from_retrieval():
    hybrid, schedule = _hybrid()
    provider = MockProvider(json.dumps({
        "suggestions": [
            {"code": "0000.00.00", "rulings": []},
            {"code": "1111.11.11", "rulings": []},
            {"code": "2222.22.22", "rulings": []},
        ],
        "confidence": 0.9,
    }))
    out = RetrievalReranker(hybrid, schedule, provider, k_rulings=4, k_hts=5).suggest(
        "stamped iron bracket to mount a shelf"
    )
    assert out["codes"]
    assert all(c != "0000.00.00" for c in out["codes"])
    assert all(s["source"] == "retrieval_fallback" for s in out["suggestions_8digit"])
    valid8 = {line.hts_digits[:8] for line in schedule.rows if len(line.hts_digits) >= 8}
    assert all(c.replace(".", "")[:8] in valid8 for c in out["codes"])


def test_code_not_in_retrieved_set_is_dropped():
    hybrid, schedule = _hybrid()
    provider = MockProvider(json.dumps({
        "suggestions": [{"code": "0101.21.00", "rulings": ["N000001"]}],
        "confidence": 0.4,
    }))
    reranker = RetrievalReranker(hybrid, schedule, provider, k_rulings=4, k_hts=5)
    retrieved = reranker.retrieve("stamped iron bracket to mount a shelf")
    assert "0101.21.00" not in retrieved.retrieval_codes
    validated = reranker.validate(parse_rerank_answer(provider.complete("x")), retrieved)
    assert "0101.21.00" in validated["dropped_not_retrieved"]
    assert "0101.21.00" not in validated["codes"]


def test_empty_description():
    hybrid, schedule = _hybrid()
    out = RetrievalReranker(hybrid, schedule, MockProvider("{}")).suggest("  ")
    assert out["ok"] is False


def test_anthropic_provider_uses_header_and_parses_text():
    captured = {}

    def post(url, headers, payload):
        captured["url"] = url
        captured["headers"] = headers
        captured["payload"] = payload
        return {"content": [{"type": "text", "text": '{"suggestions":[{"code":"7326.90.86"}]}'}]}

    p = AnthropicProvider(key="test-key-not-real", model="claude-test", post=post)
    text = p.complete("hello")
    assert "7326.90.86" in text
    assert captured["headers"]["x-api-key"] == "test-key-not-real"
    assert captured["payload"]["temperature"] == 0
    assert "anthropic.com" in captured["url"]


def test_gemini_provider_keeps_existing_path():
    def post(url, headers, payload):
        assert "generativelanguage.googleapis.com" in url
        assert headers["Authorization"] == "Bearer gemini-test"
        return {"choices": [{"message": {"content": '{"codes":["7326.90.86"]}'}}]}

    p = GeminiProvider(key="gemini-test", model="gemini-test", post=post)
    assert "7326.90.86" in p.complete("hello")


def test_get_provider_prefers_anthropic(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "a")
    monkeypatch.setenv("COPILOT_API_KEY", "g")
    p = get_provider()
    assert p.name == "anthropic"


def test_review_flag_when_reranker_and_tfidf_top1_disagree():
    from src.classify.rerank import review_flag

    same = review_flag({"codes": ["7326.90.86", "6109.10.00"]}, "7326.90.8688")
    assert same["needs_human_review"] is False
    assert same["review_reasons"] == []
    assert same["tfidf_top1"] == "7326.90.8688"

    diff = review_flag({"codes": ["6109.10.00"]}, "7326.90.86")
    assert diff["needs_human_review"] is True
    assert "6109.10.00" in diff["review_reasons"][0] and "7326.90.86" in diff["review_reasons"][0]

    assert review_flag({"codes": []}, "7326.90.86")["needs_human_review"] is True
    assert review_flag({"codes": ["7326.90.86"]}, None)["needs_human_review"] is True


def test_suggest_reports_needs_human_review_against_tfidf_top1():
    hybrid, schedule = _hybrid()
    query = "stamped iron bracket to mount a shelf"
    reranker = RetrievalReranker(hybrid, schedule, MockProvider("{}"), k_rulings=4, k_hts=5)
    tfidf_top1 = hybrid.suggest(query, top_n=3, explain=False)["suggestions_8digit"][0]["hts"]
    retrieved = reranker.retrieve(query).retrieval_codes
    second = next(c for c in retrieved if c.replace(".", "")[:8] != tfidf_top1.replace(".", "")[:8])

    def run(code):
        reply = json.dumps({"suggestions": [{"code": code, "rulings": []}], "confidence": 0.8})
        return RetrievalReranker(hybrid, schedule, MockProvider(reply), k_rulings=4, k_hts=5).suggest(query)

    agree = run(tfidf_top1)
    assert agree["codes"][0].replace(".", "")[:8] == tfidf_top1.replace(".", "")[:8]
    assert agree["needs_human_review"] is False
    assert agree["review_reasons"] == []

    disagree = run(second)
    assert disagree["codes"][0] == second
    assert disagree["needs_human_review"] is True
    assert disagree["review_reasons"]
