from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import faiss
import numpy as np


RAG_INDEX_PATH = Path("data/rag/index.faiss")
RAG_META_PATH = Path("data/rag/index.json")


def load_rag_index() -> tuple[faiss.IndexFlatIP, list[dict[str, Any]]]:
    if not RAG_INDEX_PATH.exists() or not RAG_META_PATH.exists():
        raise FileNotFoundError("RAG index missing, run scripts/build_rag_index.py")
    index = faiss.read_index(str(RAG_INDEX_PATH))
    metadata = json.loads(RAG_META_PATH.read_text())
    return index, metadata


def retrieve_snippets(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    index, metadata = load_rag_index()
    vector = _simple_embed(query)
    scores, ids = index.search(vector, top_k)
    results = []
    for idx, score in zip(ids[0], scores[0]):
        if idx < 0:
            continue
        item = dict(metadata[idx])
        item["score"] = float(score)
        results.append(item)
    return results


def _simple_embed(text: str) -> np.ndarray:
    tokens = text.lower().split()
    vec = np.zeros(128, dtype="float32")
    for tok in tokens:
        h = abs(hash(tok)) % len(vec)
        vec[h] += 1.0
    norm = np.linalg.norm(vec) or 1.0
    return (vec / norm).reshape(1, -1)
