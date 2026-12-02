#!/usr/bin/env python3
"""Tune matching settings on a VALIDATION window only, then evaluate once on the held-out test.

validation: train on rulings before 2026-01-01, score letters 2026-01-01..2026-06-30
test:       train on rulings before 2026-07-01, score the same 494 letters 2026-07-01..2026-10-09
Only single-code letters ("clean_single") are scored. Training also uses clean_primary letters.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.classify.hybrid import HybridClassifier, HybridConfig  # noqa: E402
from src.data.load_pairs import load_pairs  # noqa: E402
from src.data.parse_rulings import hts8  # noqa: E402
from src.tariff.schedule import TariffSchedule  # noqa: E402


def score(model: HybridClassifier, test: list[dict], emb: dict | None = None) -> dict:
    n = len(test)
    c = {"t1_10": 0, "t3_10": 0, "t1_8": 0, "t3_8": 0}
    for r in test:
        p = model.suggest(r["query"], top_n=3, explain=False, q_emb=(emb or {}).get(r["ruling_number"]))
        s10 = [x["hts"] for x in p["suggestions"]]
        s8 = [x["hts"] for x in p["suggestions_8digit"]]
        c["t1_10"] += r["hts"] in s10[:1]
        c["t3_10"] += r["hts"] in s10[:3]
        t8 = hts8(r["hts"])
        c["t1_8"] += t8 in [hts8(x) or x for x in s8[:1]]
        c["t3_8"] += t8 in [hts8(x) or x for x in s8[:3]]
    return {"n": n, **{k: v for k, v in c.items()}, **{k.replace("t", "p", 1): round(v / n, 4) for k, v in c.items()}}


def main(stage: str) -> None:
    rows = load_pairs(clean_only=False)
    ok = [r for r in rows if r["status"] in {"clean_single", "clean_primary"} and r["query"] and r["hts"] and not r["answer_leaked"]]
    strict = [r for r in ok if r["status"] == "clean_single"]
    catalog = TariffSchedule().article_catalog(8)
    if stage == "val":
        train = [r for r in ok if r["ruling_date"] < "2026-01-01"]
        test = [r for r in strict if "2026-01-01" <= r["ruling_date"] < "2026-07-01"]
        train_2026only = None
    else:
        train = [r for r in ok if r["ruling_date"] < "2026-07-01"]
        test = [r for r in strict if r["ruling_date"] >= "2026-07-01"]
    print(f"stage={stage} train={len(train)} test={len(test)}", flush=True)
    emb = None
    emb_path = ROOT / "data/processed/embeddings.npz"
    if emb_path.exists():
        import numpy as np
        z = np.load(emb_path, allow_pickle=False)
        emb = dict(zip(z["ids"].tolist(), z["vecs"].astype("float32")))
    grid = json.loads(sys.argv[2]) if len(sys.argv) > 2 else []
    out = []
    for g in grid:
        t0 = time.time()
        cfg = HybridConfig(**g)
        m = HybridClassifier(cfg, catalog).fit(train, emb if cfg.emb_weight > 0 else None)
        s = score(m, test, emb)
        print(f"{cfg.label():60s} 8d {s['p1_8']:.3f}/{s['p3_8']:.3f}  10d {s['p1_10']:.3f}/{s['p3_10']:.3f}  ({time.time()-t0:.0f}s)", flush=True)
        out.append({"config": g, **s})
    Path(ROOT / f"outputs/experiments_{stage}.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
