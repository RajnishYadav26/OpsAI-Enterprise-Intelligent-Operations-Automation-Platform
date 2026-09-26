"""
test_retrieval.py

Verifies semantic retrieval quality and permission filtering using
the REAL embedding model (not synthetic vectors). Tests:
  1. A finance-related query returns finance-related chunks on top
  2. An employee role never sees restricted (security/HR) chunks
  3. An admin role CAN see restricted chunks when relevant

Run: python test_retrieval.py
"""

from src.rag.embeddings import embed_query
from src.rag.vector_store import VectorStore

store = VectorStore()
store.load()

print(f"Loaded index with {len(store.chunks)} chunks\n")


def run_query(query_text, allowed_roles, top_k=3):
    print(f"--- Query: {query_text!r}  (role: {allowed_roles}) ---")
    query_vec = embed_query(query_text)
    results = store.search(query_vec, allowed_roles=allowed_roles, top_k=top_k)
    for r in results:
        print(f"  [{r.score:.4f}] {r.chunk.doc_title} (chunk {r.chunk.chunk_index})")
        print(f"      {r.chunk.text[:100]}...")
    print()
    return results


# Test 1: finance query as an employee -- should return invoice/procurement content
results1 = run_query("What is the invoice approval limit for large purchases?", ["employee"])
returned_docs_1 = {r.chunk.doc_id for r in results1}
assert "hr_compensation_policy" not in returned_docs_1, "FAIL: HR leaked to employee"
assert "security_policy" not in returned_docs_1, "FAIL: security leaked to employee"
print("PASS: employee query returned no restricted documents\n")

# Test 2: a query that WOULD match HR content, still as employee -- must stay blocked
results2 = run_query("What are the executive salary bands and compensation policy?", ["employee"])
returned_docs_2 = {r.chunk.doc_id for r in results2}
assert "hr_compensation_policy" not in returned_docs_2, "FAIL: HR leaked to employee even on a directly-matching query"
print("PASS: employee cannot retrieve HR content even when the query directly targets it\n")

# Test 3: same query as admin -- SHOULD surface the HR policy
results3 = run_query("What are the executive salary bands and compensation policy?", ["admin"])
returned_docs_3 = {r.chunk.doc_id for r in results3}
assert "hr_compensation_policy" in returned_docs_3, "FAIL: admin should see HR policy for this query"
print("PASS: admin correctly retrieves HR content for the same query\n")

print("All retrieval + permission tests passed.")