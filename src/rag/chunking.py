"""
src/rag/chunking.py

Splits policy documents into retrievable chunks, carrying forward
the document-level permission metadata onto every chunk it produces.
This matters: permission filtering happens at the CHUNK level at
retrieval time, so every chunk needs to know which roles can see it,
not just the parent document.

Chunking strategy: split on paragraph boundaries first (keeps related
sentences together), then merge small paragraphs up to a target size,
with a bit of overlap between consecutive chunks so a fact split across
a paragraph boundary isn't lost entirely in one chunk.
"""

from __future__ import annotations
from dataclasses import dataclass


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    doc_title: str
    allowed_roles: list[str]
    chunk_index: int
    text: str


def _split_paragraphs(text: str) -> list[str]:
    raw_paragraphs = text.split("\n\n")
    return [p.strip() for p in raw_paragraphs if p.strip()]


def chunk_document(
    doc_id: str,
    doc_title: str,
    allowed_roles: list[str],
    text: str,
    target_chunk_size: int = 500,
    overlap: int = 80,
) -> list[Chunk]:
    """
    target_chunk_size and overlap are in characters, not tokens --
    close enough for this scale of document and much simpler to reason
    about without pulling in a tokenizer dependency.
    """
    paragraphs = _split_paragraphs(text)
    if not paragraphs:
        return []

    chunks: list[Chunk] = []
    current = ""

    for para in paragraphs:
        candidate = f"{current}\n\n{para}".strip() if current else para

        if len(candidate) <= target_chunk_size:
            current = candidate
            continue

        # Current chunk is full -- close it out, start a new one with
        # the tail of the old chunk carried forward as overlap context.
        if current:
            chunks.append(_make_chunk(doc_id, doc_title, allowed_roles, len(chunks), current))
            tail = current[-overlap:] if overlap > 0 else ""
            current = f"{tail}\n\n{para}".strip() if tail else para
        else:
            # A single paragraph longer than target_chunk_size on its own --
            # just keep it whole rather than splitting mid-sentence.
            current = para

    if current:
        chunks.append(_make_chunk(doc_id, doc_title, allowed_roles, len(chunks), current))

    return chunks


def _make_chunk(doc_id: str, doc_title: str, allowed_roles: list[str], index: int, text: str) -> Chunk:
    return Chunk(
        chunk_id=f"{doc_id}::chunk_{index}",
        doc_id=doc_id,
        doc_title=doc_title,
        allowed_roles=allowed_roles,
        chunk_index=index,
        text=text,
    )