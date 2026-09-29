# OpsAI-Enterprise-Intelligent-Operations-Automation-Platform
An enterprise AI platform that automates document processing, data extraction, validation, anomaly detection, knowledge retrieval, analytics, and business workflows while maintaining human oversight, security, and auditability

# OpsAI — Enterprise Intelligent Operations Automation Platform

![CI](https://github.com/RajnishYadav26/OpsAI-Enterprise-Intelligent-Operations-Automation-Platform/actions/workflows/ci.yml/badge.svg)

An enterprise AI platform that automates document processing, data extraction, validation, anomaly detection, knowledge retrieval, analytics, and business workflows while maintaining human oversight, security, and auditability.

## Core design principle

**The LLM never makes the final call.** Across every phase of this system, the model is used strictly for what it's good at (extraction, natural language generation, SQL drafting) while a separate, testable layer of business rules, statistical checks, and access controls makes every consequential decision. This shows up concretely as:

- Invoice extraction (LLM) is separated from arithmetic validation and routing (deterministic code)
- Anomaly scores (ML) escalate routing decisions but never silently auto-reject anything
- RAG retrieval enforces document permissions *before* the LLM ever sees restricted content — not as a filter on its answer afterward
- Generated SQL is never executed directly; it passes through a 6-layer validation and read-only-connection gate first
- Every action is either free/deterministic and covered by an automated test, or LLM-dependent with a free mock backend for development and a documented, drop-in live backend for production

## Architecture
Document Intelligence Enterprise RAG Text-to-SQL
──────────────────── ────────────── ───────────
raw invoice text policy documents NL question
│ │ │
▼ ▼ ▼
extraction.py chunking.py sql_analyst.py
(LLM, mock+live) │ .generate_sql()
│ ▼ │
▼ embeddings.py ▼
validation.py (sentence-transformers) validate_sql()
(business rules, │ (6-layer defense:
duplicate check) ▼ allowlist, single-
│ vector_store.py statement, table
▼ (permission-filtered allowlist, row
confidence.py cosine similarity) limit, read-only
(routing decision) │ conn, timeout)
│ ▼ │
▼ answer.py ▼
anomaly.py (LLM + citations + opsai.db (SQLite,
(Isolation Forest, injection defense) read-only exec)
escalates routing)
│
▼
pipeline.py ──────► logs/pipeline_log.jsonl ──────► reports.py / review.py
│ │
▼ ▼
generate_report.py │
app.py (FastAPI, API-key auth)
+ dashboard.html
(containerized via Docker)
│
▼
tests/ (pytest, 52+ tests)
.github/workflows/ci.yml
(auto-runs tests + eval + Docker
build on every push)


## Phases built

| Phase | What it does | Key files |
|---|---|---|
| 1. Document Intelligence | Invoice extraction → schema/business-rule validation → confidence-based routing | `schema.py`, `extraction.py`, `validation.py`, `confidence.py`, `pipeline.py` |
| 2. Anomaly Detection | Isolation Forest over vendor-relative features (z-score, tax ratio, frequency), with rule-based explanations | `features.py`, `anomaly.py` |
| 3. Review Dashboard | Human-in-the-loop queue with an append-only decision audit trail, API-key authenticated | `review.py`, `app.py`, `dashboard.html` |
| 4. Enterprise RAG | Permission-filtered retrieval over policy documents, with citation and prompt-injection defense | `chunking.py`, `embeddings.py`, `vector_store.py`, `answer.py` |
| 5. Text-to-SQL | NL → LLM-drafted SQL → 6-layer validated, read-only, rate-limited execution | `sql_analyst.py` |
| — | Automated reporting over the pipeline's own audit log | `reports.py`, `generate_report.py` |
| — | Test suite, containerization, and CI | `tests/`, `pytest.ini`, `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml` |

## Verified results

- **Routing accuracy:** 12/12 (100%) on the labeled synthetic invoice set
- **Automation rate:** 41.7% (5 auto-processed / 5 human review / 2 rejected) — a deliberately conservative number, not inflated
- **Anomaly detection:** 90% recall / 90% precision on held-out synthetic labels the model never trained on
- **RAG access control:** confirmed an employee-role query never receives HR/security content in its retrieval context, even when a document scoring highest relevance (0.76) directly referenced that content in an embedded prompt-injection attempt
- **SQL security:** 10/10 attack patterns blocked (DROP, DELETE, UPDATE, INSERT, stacked queries, `sqlite_master` access, `ATTACH DATABASE`, `PRAGMA`); confirmed that even bypassing the validation layer entirely, the read-only SQLite connection itself refuses writes (`attempt to write a readonly database`)
- **Test suite:** 52+ automated pytest tests across routing precedence, business-rule validation, duplicate detection, chunking, SQL security, review workflow, and API authentication — all passing, re-verified on every push via CI
- **CI/CD:** GitHub Actions runs the full test suite, retrains the anomaly model, re-evaluates routing accuracy, and rebuilds + smoke-tests the Docker image on every push, on a clean machine independent of any local environment

## Documented failure cases

Real bugs caught and fixed during development — kept as evidence of process, not hidden:

1. **Regex substring bug:** the mock extractor's `total` field regex initially matched inside `"Subtotal:"` due to substring overlap. Fixed with a negative lookbehind (`(?<!Sub)Total:`), caught by a unit test before it reached the live backend.
2. **Small-sample z-score instability:** a normal invoice early in a vendor's history (few prior invoices to compare against) produced a misleadingly large z-score (-9.15), a genuine limitation of vendor-relative statistics on thin history — documented rather than papered over.
3. **Retrieval doesn't imply exposure:** the prompt-injection test document scored *highest relevance* of any document for its target query, proving that "the poisoned document won't get retrieved" is not a valid safety assumption — the real defense had to be architectural (permission filtering before retrieval), not probabilistic (hoping it doesn't surface).
4. **A file that was never committed:** `train_and_test_anomaly.py` existed and worked locally but had never actually been saved to disk in a trackable state, so it was silently missing from the repository. Local testing never caught this because the local file was present; the very first CI run did, immediately, with a clear `No such file or directory` error — a concrete example of why CI exists even for a solo project.

## Tech stack

Python 3.13 · Pydantic · scikit-learn (Isolation Forest) · sentence-transformers (`all-MiniLM-L6-v2`, local/offline) · NumPy · SQLite · FastAPI · Docker · GitHub Actions · pytest · Anthropic Claude API (mock backend available for every LLM-dependent component, so the full pipeline is testable without API cost)

## Running it

### Local development

```bash
pip install -r requirements.txt

# Phase 1-2: document intelligence + anomaly detection
python scripts/generate_training_data.py
python train_and_test_anomaly.py
python eval/evaluate.py

# Phase 3: review dashboard (requires OPSAI_API_KEY)
export OPSAI_API_KEY=pick-any-secret-you-like
uvicorn app:app --reload --port 8010
# then open dashboard.html directly in a browser and sign in with the same key

# Phase 4: RAG
python scripts/generate_policy_docs.py
python build_index.py
python test_retrieval.py          # or test_injection_defense.py

# Phase 5: text-to-SQL
python scripts/build_database.py
python test_sql_security.py

# Full automated test suite
pytest tests/ -v
```

### Docker

```bash
export OPSAI_API_KEY=pick-any-secret-you-like
docker compose up --build
# API available at http://127.0.0.1:8010 (host port 8010 -> container port 8000)
# health check: http://127.0.0.1:8010/health
```

### CI

Every push to `main` and every pull request automatically runs, via `.github/workflows/ci.yml`:
- The full pytest suite
- A fresh retrain of the anomaly model
- Routing accuracy evaluation (fails the build on any mismatch)
- A Docker image build and container health-check smoke test

## Known scope limits

Deliberately out of scope for a portfolio system: multi-tenant isolation, Prometheus/Grafana monitoring, and full OAuth/JWT-based RBAC (the dashboard uses a single shared API key rather than per-user roles — a real, honest simplification for a single-reviewer demo system, not a claim of enterprise-grade auth). The live LLM backends (extraction, RAG answering, SQL generation) are implemented and follow the same mock/live pattern throughout the codebase, but were deliberately left untested against the real Anthropic API to avoid incurring cost — every claim in this README is backed by the free, deterministic mock-backend test suite, and the live paths are drop-in swaps of the exact same interface.