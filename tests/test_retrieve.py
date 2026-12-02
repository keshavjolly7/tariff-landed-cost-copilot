from src.classify.retrieve import RulingRetriever


def test_retriever_ranks_similar_description_first():
    train = [
        {"ruling_number": "N1", "ruling_date": "2026-01-01", "hts": "8481.90.3000", "hts8": "8481.90.30",
         "query": "iron valve stem for a natural gas utility bypass valve", "subject": "valve stem from China",
         "source_url": "https://rulings.cbp.gov/ruling/N1"},
        {"ruling_number": "N2", "ruling_date": "2026-01-02", "hts": "9506.99.6080", "hts8": "9506.99.60",
         "query": "modular freestanding high ropes course system with steel poles and platforms",
         "subject": "high ropes course from Germany", "source_url": "https://rulings.cbp.gov/ruling/N2"},
        {"ruling_number": "N3", "ruling_date": "2026-01-03", "hts": "1211.90.8940", "hts8": "1211.90.89",
         "query": "dried basil seeds packed in jars for use as a food ingredient",
         "subject": "basil seeds from India", "source_url": "https://rulings.cbp.gov/ruling/N3"},
    ]
    r = RulingRetriever(k_neighbors=3).fit(train)
    out = r.suggest("a steel and iron valve stem used as a manual actuator in a gas valve", top_n=3)
    assert out["ok"]
    assert out["suggestions"][0]["hts"] == "8481.90.3000"
    assert out["suggestions"][0]["rulings"][0]["ruling_number"] == "N1"
