"""
src/rag/embeddings.py

Wraps a local embedding model (no external API key needed). Uses
sentence-transformers' all-MiniLM-L6-v2 -- small (~80MB), fast on CPU,
and good enough for this scale of document set. First run downloads
the model from HuggingFace; after that it's cached locally and works
offline.
"""

from __future__ import annotations
from sentence_transformers import SentenceTransformer

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embeds a batch of texts (e.g. document chunks at indexing time)."""
    model = _get_model()
    embeddings = model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)
    return embeddings.tolist()


def embed_query(text: str) -> list[float]:
    """Embeds a single query string at retrieval time."""
    return embed_texts([text])[0]