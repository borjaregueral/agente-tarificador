from __future__ import annotations

import json
from pathlib import Path

import faiss
import numpy as np


RAG_DIR = Path("data/rag")
INDEX_PATH = RAG_DIR / "index.faiss"
META_PATH = RAG_DIR / "index.json"


def _simple_embed(text: str) -> np.ndarray:
    tokens = text.lower().split()
    vec = np.zeros(128, dtype="float32")
    for tok in tokens:
        h = abs(hash(tok)) % len(vec)
        vec[h] += 1.0
    norm = np.linalg.norm(vec) or 1.0
    return vec / norm


def main() -> None:
    snippets = []
    for path in RAG_DIR.glob("*.txt"):
        for line in path.read_text().splitlines():
            line = line.strip()
            if line:
                snippets.append({"text": line, "source": path.name})

    vectors = np.vstack([_simple_embed(s["text"]) for s in snippets]).astype("float32")
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    faiss.write_index(index, str(INDEX_PATH))
    META_PATH.write_text(json.dumps(snippets, indent=2))
    print(f"Indexed {len(snippets)} snippets")


if __name__ == "__main__":
    main()
