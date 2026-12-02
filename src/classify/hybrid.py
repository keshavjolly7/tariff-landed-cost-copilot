"""Hybrid HTS suggester: nearest past rulings + official HTS article text. No API key.

1. Each past ruling is turned into a vector (word TF-IDF, optionally character n-gram TF-IDF).
2. The k most similar past rulings vote for their HTS code, weighted by similarity ** power.
3. Optionally the official HTS article description for each candidate code adds a small bonus
   (weight `lam`), and the best article matches are also allowed in as candidates.

Everything is explainable: the output lists the rulings that voted and each code's score parts.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from src.data.parse_rulings import hts8

BOILERPLATE = [
    r"^the tariff classification of\s+",
    r"\bin your (?:letter|email|request|submission)[^.]*\.",
    r"\byou (?:requested|suggest|proposed|state|stated|indicate)[^.]*\.",
    r"\b(?:images?|photographs?|pictures?|samples?|product literature|specification sheet)[^.]*(?:provided|submitted|accompanied|enclosed)[^.]*\.",
]
BOILER_RE = [re.compile(p, re.I) for p in BOILERPLATE]
FROM_COUNTRY_RE = re.compile(r"\bfrom\s+(?:the\s+)?[A-Z][A-Za-z.'’-]+(?:\s+[A-Z][A-Za-z.'’-]+){0,2}(?=\s|$|[.,;])")


def clean_for_matching(text: str) -> str:
    """Light, answer-independent cleaning: drop letter boilerplate and origin phrases."""
    t = text or ""
    for rx in BOILER_RE:
        t = rx.sub(" ", t)
    t = FROM_COUNTRY_RE.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


@dataclass
class HybridConfig:
    use_char: bool = False
    char_weight: float = 0.5      # share of the char-gram similarity in the blended similarity
    clean: bool = False
    k: int = 15
    power: float = 1.0
    lam: float = 0.0              # weight of HTS article-text similarity at the 8-digit level (0 = rulings only)
    lam10: float | None = None    # same at the 10-digit level; None = use lam
    article_candidates: int = 10
    max_chars: int = 2000
    emb_weight: float = 0.0       # share of local-embedding similarity (needs precomputed vectors)

    def label(self) -> str:
        return (
            f"char={self.use_char}/{self.char_weight} clean={self.clean} k={self.k} "
            f"p={self.power} lam={self.lam}/{self.lam10} emb={self.emb_weight}"
        )


def _word_vec() -> TfidfVectorizer:
    return TfidfVectorizer(lowercase=True, ngram_range=(1, 2), max_df=0.9, stop_words="english", sublinear_tf=True)


def _char_vec() -> TfidfVectorizer:
    return TfidfVectorizer(
        lowercase=True, analyzer="char_wb", ngram_range=(3, 5), max_df=0.9, sublinear_tf=True, max_features=250_000
    )


class HybridClassifier:
    def __init__(self, config: HybridConfig | None = None, catalog: list[tuple[str, str]] | None = None):
        self.cfg = config or HybridConfig()
        self.catalog = catalog or []
        self.records: list[dict] = []

    # ---- fitting -------------------------------------------------------
    def _prep(self, text: str) -> str:
        t = clean_for_matching(text) if self.cfg.clean else (text or "")
        return t[: self.cfg.max_chars]

    def fit(self, records: list[dict], embeddings: dict | None = None) -> "HybridClassifier":
        self.records = [r for r in records if r.get("query") and r.get("hts")]
        if not self.records:
            raise ValueError("No training rulings with a query and an HTS code.")
        docs = [self._prep(r["query"]) for r in self.records]
        self.wv = _word_vec()
        self.wm = self.wv.fit_transform(docs)
        self.cv = self.cm = None
        if self.cfg.use_char:
            self.cv = _char_vec()
            self.cm = self.cv.fit_transform(docs)
        self.emb = None
        if embeddings is not None and self.cfg.emb_weight > 0:
            self.emb = np.stack([embeddings[r["ruling_number"]] for r in self.records]).astype(np.float32)
        self.hts_list = [r["hts"] for r in self.records]
        self.h8_list = [r.get("hts8") or hts8(r["hts"]) for r in self.records]
        if self.catalog and (self.cfg.lam > 0 or (self.cfg.lam10 or 0) > 0):
            self.art_codes = [c for c, t in self.catalog if t.strip()]
            texts = [t for c, t in self.catalog if t.strip()]
            self.av = _word_vec()
            self.am = self.av.fit_transform(texts)
            self.art_text = dict(zip(self.art_codes, texts))
            self.art_h8 = [hts8(c) or c for c in self.art_codes]
        return self

    # ---- scoring -------------------------------------------------------
    def similarities(self, text: str, q_emb=None) -> np.ndarray:
        q = self._prep(text)
        s = (self.wm @ self.wv.transform([q]).T).toarray().ravel()
        if self.cm is not None:
            sc = (self.cm @ self.cv.transform([q]).T).toarray().ravel()
            s = (1 - self.cfg.char_weight) * s + self.cfg.char_weight * sc
        if self.emb is not None and q_emb is not None:
            se = np.clip(self.emb @ np.asarray(q_emb, dtype=np.float32), 0.0, None)
            s = (1 - self.cfg.emb_weight) * s + self.cfg.emb_weight * se
        return s

    def _vote(self, order, sims, key_list, level_codes):
        votes: dict[str, float] = {}
        support: dict[str, int] = {}
        for i in order:
            c = key_list[i]
            votes[c] = votes.get(c, 0.0) + max(float(sims[i]), 0.0) ** self.cfg.power
            support[c] = support.get(c, 0) + 1
        return votes, support

    def suggest(self, description: str, top_n: int = 3, explain: bool = True, q_emb=None) -> dict:
        text = (description or "").strip()
        if not text:
            return {"ok": False, "reason": "No part description was provided.", "suggestions": []}
        sims = self.similarities(text, q_emb)
        k = min(self.cfg.k, len(self.records))
        order = np.argpartition(-sims, k - 1)[:k]
        order = order[np.argsort(-sims[order])]
        v10, s10 = self._vote(order, sims, self.hts_list, None)
        v8, s8 = self._vote(order, sims, self.h8_list, None)

        art10: dict[str, float] = {}
        art8: dict[str, float] = {}
        lam10 = self.cfg.lam if self.cfg.lam10 is None else self.cfg.lam10
        if (self.cfg.lam > 0 or lam10 > 0) and hasattr(self, "av"):
            qa = (self.am @ self.av.transform([clean_for_matching(text) if self.cfg.clean else text]).T).toarray().ravel()
            for code, h, s in zip(self.art_codes, self.art_h8, qa):
                if len(re.sub(r"\D", "", code)) >= 10:
                    art10[code] = float(s)
                art8[h] = max(art8.get(h, 0.0), float(s))
            top_art = np.argsort(-qa)[: self.cfg.article_candidates]
            for i in top_art:
                c = self.art_codes[int(i)]
                if lam10 > 0 and len(re.sub(r"\D", "", c)) >= 10:
                    v10.setdefault(c, 0.0)
                v8.setdefault(self.art_h8[int(i)], 0.0)

        def rank(votes, art, support, lam):
            total = sum(votes.values()) or 1.0
            scored = []
            for c, v in votes.items():
                share = v / total
                bonus = lam * art.get(c, 0.0)
                scored.append((share + bonus, share, bonus, c))
            scored.sort(key=lambda x: -x[0])
            norm = sum(max(s[0], 0.0) for s in scored) or 1.0
            return [
                {"code": c, "score": sc, "confidence": sc / norm, "ruling_share": sh, "article_bonus": bo, "support": support.get(c, 0)}
                for sc, sh, bo, c in scored[:top_n]
            ]

        r10 = rank(v10, art10, s10, lam10)
        r8 = rank(v8, art8, s8, self.cfg.lam)
        out = {
            "ok": True,
            "method": "hybrid_ruling_vote_plus_article_text" if self.cfg.lam > 0 else "ruling_vote",
            "config": self.cfg.label(),
            "suggestions": [self._pack(x, order, sims, level=10) for x in r10] if explain else [{"hts": x["code"]} for x in r10],
            "suggestions_8digit": [
                {"hts": x["code"], "hts8": x["code"], "confidence": round(float(x["confidence"]), 4), "support": int(x["support"])}
                for x in r8
            ],
        }
        if explain:
            out["neighbors"] = [self._neighbor(int(i), float(sims[i])) for i in order[:10]]
        return out

    def _neighbor(self, i: int, sim: float) -> dict:
        r = self.records[i]
        return {
            "ruling_number": r["ruling_number"],
            "ruling_date": r.get("ruling_date", ""),
            "hts": r["hts"],
            "hts8": self.h8_list[i],
            "subject": r.get("subject", ""),
            "similarity": round(sim, 4),
            "source_url": r.get("source_url") or f"https://rulings.cbp.gov/ruling/{r['ruling_number']}",
        }

    def _pack(self, x: dict, order, sims, level: int) -> dict:
        code = x["code"]
        cites = []
        for i in order:
            if self.hts_list[i] == code:
                cites.append(self._neighbor(int(i), float(sims[i])))
        cites = cites[:5]
        art = self.art_text.get(code, "")[:300] if hasattr(self, "art_text") else ""
        return {
            "hts": code,
            "hts8": hts8(code) or code,
            "score": round(float(x["confidence"]), 4),
            "support": int(x["support"]),
            "ruling_share": round(float(x["ruling_share"]), 4),
            "article_bonus": round(float(x["article_bonus"]), 4),
            "article_text": art,
            "rulings": cites,
        }
