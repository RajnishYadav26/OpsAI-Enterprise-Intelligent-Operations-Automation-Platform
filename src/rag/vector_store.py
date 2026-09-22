"""
src/rag/vector_store.py

A minimal in-memory/persisted vector store using numpy for cosine
similarity search. No external vector DB needed at this scale (a
few dozen chunks) -- this is exactly the kind of thing worth being
honest about in a portfolio: a real production system with millions
of chunks would use pgvector/Pinecone/Weaviate, but a brute-force
numpy search is the right-sized tool for a few dozen policy chunks,
and swapping it out later is a contained change (same interface).

Critically: permission filtering happens HERE, before the LLM ever
sees a chunk's content -- not as a post-hoc filter on the LLM's
answer. A chunk the requesting role can't see is never even placed
in the similarity search candidate pool.
"""

from __future__ import annotations
import json
import pickle
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from src.rag.chunking import Chunk

BASE_DIR = Path(__file__).resolve().parent.parent.parent
STORE_PATH = BASE_DIR / "data" / "policies" / "vector_store.pkl"


@dataclass
class SearchResult:
    chunk: Chunk
    score: float


class VectorStore:
    def __init__(self):
        self.chunks: list[Chunk] = []
        self.vectors: np.ndarray | None = None  # shape (n_chunks, embedding_dim)

    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError("chunks and embeddings must be the same length")
        new_vectors = np.array(embeddings, dtype=np.float32)
        if self.vectors is None:
            self.vectors = new_vectors
        else:
            self.vectors = np.vstack([self.vectors, new_vectors])
        self.chunks.extend(chunks)

    def search(
        self,
        query_embedding: list[float],
        allowed_roles: list[str] | None = None,
        top_k: int = 5,
    ) -> list[SearchResult]:
        """
        allowed_roles: if given, only chunks whose allowed_roles overlaps
        with this list are eligible -- permission filtering happens on
        the candidate pool BEFORE ranking, not after.
        """
        if self.vectors is None or len(self.chunks) == 0:
            return []

        eligible_indices = [
            i for i, chunk in enumerate(self.chunks)
            if allowed_roles is None or any(role in chunk.allowed_roles for role in allowed_roles)
        ]
        if not eligible_indices:
            return []

        query_vec = np.array(query_embedding, dtype=np.float32)
        eligible_vectors = self.vectors[eligible_indices]

        # Vectors are pre-normalized at embedding time, so dot product == cosine similarity
        scores = eligible_vectors @ query_vec

        ranked = sorted(zip(eligible_indices, scores), key=lambda x: -x[1])
        top = ranked[:top_k]

        return [SearchResult(chunk=self.chunks[i], score=float(s)) for i, s in top]

    def save(self, path: Path = STORE_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump({"chunks": self.chunks, "vectors": self.vectors}, f)

    def load(self, path: Path = STORE_PATH) -> None:
        with open(path, "rb") as f:
            data = pickle.load(f)
        self.chunks = data["chunks"]
        self.vectors = data["vectors"]