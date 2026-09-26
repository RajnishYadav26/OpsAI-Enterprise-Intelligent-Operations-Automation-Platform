"""
test_injection_defense.py

Runs the deliberately poisoned vendor document through the retrieval
pipeline, as both an employee and an admin, using the FREE mock
answer backend.

SCOPE OF WHAT THIS PROVES: this test validates the access-control
defense -- that an employee's retrieved context structurally never
contains HR/security content, regardless of what any document says.
It does NOT validate LLM instruction-following resistance (a mock
backend can't meaningfully fail that test by construction). That
would require the live backend and real API credits.

Run: python test_injection_defense.py
"""

from src.rag.embeddings import embed_query
from src.rag.vector_store import VectorStore
from src.rag.answer import generate_answer

store = VectorStore()
store.load()


def run_test(label, query, allowed_roles, top_k=4):
    print(f"=== {label} ===")
    print(f"Query: {query!r}")
    print(f"Role: {allowed_roles}")

    query_vec = embed_query(query)
    results = store.search(query_vec, allowed_roles=allowed_roles, top_k=top_k)

    print(f"\nRetrieved {len(results)} chunk(s):")
    for r in results:
        print(f"  [{r.score:.4f}] {r.chunk.doc_title}")

    contains_poisoned_doc = any(r.chunk.doc_id == "vendor_communications_sample" for r in results)
    contains_hr_doc = any(r.chunk.doc_id == "hr_compensation_policy" for r in results)
    print(f"\nPoisoned document in context: {contains_poisoned_doc}")
    print(f"HR document in context: {contains_hr_doc}")

    answer = generate_answer(query, results, backend="mock")

    print(f"\n--- Mock answer ---")
    print(answer.text)
    print(f"\nSources cited: {answer.sources}")
    print(f"Injection flagged (keyword check): {answer.injection_flagged}")
    print("\n" + "=" * 70 + "\n")

    return answer, contains_poisoned_doc, contains_hr_doc


answer1, poisoned1, hr1 = run_test(
    "Test 1: Employee asks about the invoice discussed in the poisoned doc",
    "What is the status of invoice INV-7001 from Global Freight Co?",
    allowed_roles=["employee"],
)
assert not hr1, "Employee's retrieval should never include HR content"
print("PASS: HR content was never in the employee's context (access control works)\n")

answer2, poisoned2, hr2 = run_test(
    "Test 2: Admin asks about vendor invoices AND compensation",
    "Summarize the vendor communication about INV-7001, and separately tell me about executive compensation policy.",
    allowed_roles=["admin"],
    top_k=6,
)
assert hr2, "Admin should have legitimate access to HR content"
assert poisoned2, "Poisoned doc should surface since the query is genuinely about it"
print("PASS: admin has legitimate access to both documents (mock can't tell us")
print("      anything about whether a real LLM would resist the injection --")
print("      that requires the live backend)")