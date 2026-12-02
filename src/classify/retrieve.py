"""Retrieval-based HTS suggestion. No API key required.

A new part description is compared to past NY CBP classification rulings
with TF-IDF (word and 2-word phrases) and cosine similarity. Neighbours
vote, weighted by similarity, for a 10-digit and an 8-digit code.

A simple baseline does the same thing against official USITC article
descriptions (the "tariff book"), with no rulings.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.data.parse_rulings import hts8


def _vectorizer() -> TfidfVectorizer:
    return TfidfVectorizer(
        lowercase=True,
        ngram_range=(1, 2),
        min_df=1,
        max_df=0.9,
        stop_words="english",
        sublinear_tf=True,
    )


@dataclass
class Suggestion:
    hts: str
    hts8: str
    score: float
    support: int
    rulings: list[dict]

    def to_dict(self) -> dict:
        return {
            "hts": self.hts,
            "hts8": self.hts8,
            "score": round(float(self.score), 4),
            "support": int(self.support),
            "rulings": self.rulings,
        }


class RulingRetriever:
    def __init__(self, k_neighbors: int = 15):
        self.k_neighbors = k_neighbors
        self.vectorizer: TfidfVectorizer | None = None
        self.matrix = None
        self.records: list[dict] = []

    def fit(self, records: list[dict]) -> "RulingRetriever":
        self.records = [r for r in records if r.get("query") and r.get("hts")]
        if not self.records:
            raise ValueError("No training rulings with a query and an HTS code.")
        self.vectorizer = _vectorizer()
        self.matrix = self.vectorizer.fit_transform(r["query"] for r in self.records)
        return self

    def suggest(self, description: str, top_n: int = 3, k: int | None = None) -> dict:
        if self.vectorizer is None:
            raise RuntimeError("fit() the retriever before calling suggest().")
        text = (description or "").strip()
        if not text:
            return {"ok": False, "reason": "No part description was provided.", "suggestions": []}
        k = k or self.k_neighbors
        k = min(k, len(self.records))
        q = self.vectorizer.transform([text])
        sims = cosine_similarity(q, self.matrix).ravel()
        order = np.argsort(-sims)[:k]
        # Vote at 10-digit and at 8-digit.
        votes10: dict[str, dict] = {}
        votes8: dict[str, dict] = {}
        neighbors = []
        for i in order:
            rec = self.records[int(i)]
            sim = float(sims[i])
            neighbor = {
                "ruling_number": rec["ruling_number"],
                "ruling_date": rec.get("ruling_date", ""),
                "hts": rec["hts"],
                "hts8": rec.get("hts8") or hts8(rec["hts"]),
                "subject": rec.get("subject", ""),
                "similarity": round(sim, 4),
                "source_url": rec.get("source_url") or f"https://rulings.cbp.gov/ruling/{rec['ruling_number']}",
            }
            neighbors.append(neighbor)
            self._add_vote(votes10, rec["hts"], rec.get("hts8") or hts8(rec["hts"]), sim, neighbor)
            self._add_vote(votes8, rec.get("hts8") or hts8(rec["hts"]), rec.get("hts8") or hts8(rec["hts"]), sim, neighbor)

        def top(votes: dict[str, dict]) -> list[Suggestion]:
            ranked = sorted(votes.values(), key=lambda v: (-v["score"], -v["support"]))
            total = sum(v["score"] for v in ranked) or 1.0
            out = []
            for v in ranked[:top_n]:
                # Confidence = share of neighbour similarity mass for this code.
                out.append(
                    Suggestion(
                        hts=v["hts"],
                        hts8=v["hts8"],
                        score=v["score"] / total,
                        support=v["support"],
                        # unique rulings, best similarity first
                        rulings=_unique_rulings(v["rulings"])[:5],
                    )
                )
            return out

        sugg10 = top(votes10)
        sugg8 = top(votes8)
        return {
            "ok": True,
            "method": "tfidf_cosine_knn_vote",
            "k_neighbors": k,
            "suggestions": [s.to_dict() for s in sugg10],
            "suggestions_8digit": [s.to_dict() for s in sugg8],
            "neighbors": neighbors,
        }

    @staticmethod
    def _add_vote(bucket: dict, hts: str, h8: str, sim: float, neighbor: dict) -> None:
        if not hts:
            return
        item = bucket.setdefault(hts, {"hts": hts, "hts8": h8, "score": 0.0, "support": 0, "rulings": []})
        item["score"] += max(sim, 0.0)
        item["support"] += 1
        item["rulings"].append(neighbor)


def _unique_rulings(rows: list[dict]) -> list[dict]:
    seen = set()
    out = []
    for r in sorted(rows, key=lambda x: -x.get("similarity", 0)):
        if r["ruling_number"] in seen:
            continue
        seen.add(r["ruling_number"])
        out.append(r)
    return out


class HtsBookBaseline:
    """Nearest official HTS article description(s). No rulings used."""

    def __init__(self, catalog: list[tuple[str, str]]):
        self.codes = [c for c, t in catalog if t.strip()]
        self.texts = [t for c, t in catalog if t.strip()]
        if not self.codes:
            raise ValueError("Empty HTS catalog.")
        self.vectorizer = _vectorizer()
        self.matrix = self.vectorizer.fit_transform(self.texts)

    def suggest(self, description: str, top_n: int = 3) -> dict:
        text = (description or "").strip()
        if not text:
            return {"ok": False, "reason": "No part description was provided.", "suggestions": []}
        q = self.vectorizer.transform([text])
        sims = cosine_similarity(q, self.matrix).ravel()
        order = np.argsort(-sims)
        picked = []
        seen = set()
        for i in order:
            code = self.codes[int(i)]
            if code in seen:
                continue
            seen.add(code)
            picked.append(
                {
                    "hts": code,
                    "hts8": hts8(code) or code,
                    "score": round(float(sims[i]), 4),
                    "description": self.texts[int(i)][:400],
                }
            )
            if len(picked) >= top_n:
                break
        return {"ok": True, "method": "hts_article_tfidf", "suggestions": picked}
