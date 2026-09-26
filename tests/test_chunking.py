"""
tests/test_chunking.py

Tests src/rag/chunking.py — the document splitter that carries
permission metadata onto every chunk.
"""

from src.rag.chunking import chunk_document


def test_empty_text_produces_no_chunks():
    chunks = chunk_document("doc1", "Doc One", ["admin"], "")
    assert chunks == []


def test_single_short_paragraph_produces_one_chunk():
    text = "This is a short single paragraph."
    chunks = chunk_document("doc1", "Doc One", ["employee", "admin"], text)
    assert len(chunks) == 1
    assert chunks[0].text == text
    assert chunks[0].chunk_index == 0


def test_permission_metadata_carried_onto_every_chunk():
    text = "\n\n".join([f"Paragraph number {i} with some filler text to add length." for i in range(20)])
    allowed_roles = ["manager", "admin"]
    chunks = chunk_document("restricted_doc", "Restricted Doc", allowed_roles, text)

    assert len(chunks) > 1, "expected the long text to split into multiple chunks"
    for chunk in chunks:
        assert chunk.allowed_roles == allowed_roles, "every chunk must carry the same permissions as its parent document"


def test_chunk_ids_are_unique_and_sequential():
    text = "\n\n".join([f"Paragraph {i} " + ("word " * 30) for i in range(10)])
    chunks = chunk_document("doc2", "Doc Two", ["admin"], text)

    ids = [c.chunk_id for c in chunks]
    assert len(ids) == len(set(ids)), "chunk_ids must be unique"

    indices = [c.chunk_index for c in chunks]
    assert indices == list(range(len(chunks))), "chunk_index should be sequential starting from 0"


def test_no_chunk_wildly_exceeds_target_size():
    text = "\n\n".join([f"Paragraph {i} " + ("word " * 30) for i in range(15)])
    chunks = chunk_document("doc3", "Doc Three", ["admin"], text, target_chunk_size=200)

    # Allow some slack since a single oversized paragraph is kept whole
    # rather than split mid-sentence, but no chunk should be dramatically over.
    for chunk in chunks:
        assert len(chunk.text) < 400, f"chunk unexpectedly large: {len(chunk.text)} chars"


def test_single_paragraph_longer_than_target_is_kept_whole():
    long_paragraph = "word " * 200  # ~1000 chars, one paragraph, no \n\n breaks
    chunks = chunk_document("doc4", "Doc Four", ["admin"], long_paragraph, target_chunk_size=200)

    assert len(chunks) == 1, "a single long paragraph with no natural break should not be split mid-sentence"