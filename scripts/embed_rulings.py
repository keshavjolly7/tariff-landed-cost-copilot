#!/usr/bin/env python3
"""OPTIONAL: embed ruling descriptions with a free local model (sentence-transformers).

Needs `pip install sentence-transformers` (pulls in PyTorch, about 1 GB). Not required for the app.
Writes data/processed/embeddings.npz (ruling numbers + float16 vectors).
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MODEL = "sentence-transformers/all-MiniLM-L6-v2"


def main() -> None:
    from sentence_transformers import SentenceTransformer

    csv.field_size_limit(10_000_000)
    rows = [r for r in csv.DictReader(open(ROOT / "data/processed/rulings_parsed.csv", encoding="utf-8"))
            if r["status"] in {"clean_single", "clean_primary"} and r["query"]]
    model = SentenceTransformer(MODEL, device="cpu")
    model.max_seq_length = 256
    vecs = model.encode([r["query"][:1500] for r in rows], batch_size=64, normalize_embeddings=True, show_progress_bar=True)
    out = ROOT / "data/processed/embeddings.npz"
    np.savez_compressed(out, ids=np.array([r["ruling_number"] for r in rows]), vecs=vecs.astype(np.float16), model=MODEL)
    print("wrote", out, vecs.shape)


if __name__ == "__main__":
    main()
