"""
build_index.py

Builds the RAG vector index from all policy documents: reads the
manifest, chunks each document, embeds every chunk, and saves the
resulting vector store to disk.

Run: python build_index.py
"""

import json
from pathlib import Path

from src.rag.chunking import chunk_document
from src.rag.embeddings import embed_texts
from src.rag.vector_store import VectorStore

POLICIES_DIR = Path("data/policies")


def build():
    manifest = json.loads((POLICIES_DIR / "manifest.json").read_text())

    all_chunks = []
    for doc in manifest:
        text = (POLICIES_DIR / doc["file"]).read_text()
        chunks = chunk_document(doc["id"], doc["title"], doc["allowed_roles"], text)
        all_chunks.extend(chunks)
        print(f"  {doc['id']}: {len(chunks)} chunk(s)")

    print(f"\nTotal chunks to embed: {len(all_chunks)}")
    print("Embedding (first run downloads the model, ~80MB)...")

    texts = [c.text for c in all_chunks]
    embeddings = embed_texts(texts)

    store = VectorStore()
    store.add(all_chunks, embeddings)
    store.save()

    print(f"\nIndex built and saved. {len(all_chunks)} chunks across {len(manifest)} documents.")


if __name__ == "__main__":
    build()