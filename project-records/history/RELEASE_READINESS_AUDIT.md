# Release readiness audit

Date: 2026-12-25. "Verified" means tested by automation **and** seen working in the running product. Paths are relative to `codeautopsy/` unless they start with `codeautopsy-web/`.

| Requirement | Implementation | Automated tests | Seen in the running product | Status | Remaining |
|---|---|---|---|---|---|
| Ingestion of a fixed commit, isolation between repositories | `ingestion/`, `POST /api/repos/ingest`, `chunking/vector_store.py` | `test_phase1`, `test_phase3_blueprint`, `test_product_journey` | five repositories; commit shown; conversations and sources separate | verified | – |
| Parsing and indexing | `parsing/`, `chunking/`, `POST /api/parse`, `/api/chunk` | `test_phase2`, `test_phase3`, `test_parse_timeout` | Windows and Docker give the same 214 chunks for itsdangerous | verified after a fix | – |
| Overview: correct, with origin | `architecture/brief.py`, `GET /api/architecture/{repo}/overview` | `test_brief`, `test_architecture_blueprint_pages` | microblog, itsdangerous, p-limit, mux | partially verified | Libraries outside Python can have no "important files"; the page says so. Go's own `net` package is listed as a library |
| Search and follow-ups | `rag/hybrid_retriever.py`, `rag/followup.py` | `test_followup`, `test_exact_facts`, `test_reranker_reliability` | expected code found for 24 of 25 questions | verified | – |
| Answers correct; refusal | `rag/rag_pipeline.py`, `prompts/`, `POST /api/qa` | `test_qa_integrity`, `test_qa_conversation` | 20 of 25 right, 4 partly, 1 wrong; 4 of 4 refused | partially verified | Model errors remain and are not always flagged |
| Citation integrity | `api/citations.py`, `api/source_window.py` | `test_qa_citations`, `test_source_window` | 121 of 121; the cited lines are marked | verified | – |
| Cited code supports the statement | `rag/faithfulness_guard.py`, `rag/exact_facts.py` | `test_exact_facts`, `test_qa_integrity` | caution on 5 of 12 answers with an error | partially verified | Only a reader can decide this |
| Local model stays local | `rag/model_router.py`, `rag/llm_client.py` | `test_local_only_routing`, `test_ollama_client` | failed local calls never became an answer from another model | verified | – |
| Timeout and stop | `rag/cancellation.py` | `test_cancellation` | stopped with the real model; 2 s limit | verified | Calls to cloud models are not aborted |
| Errors and retry | `api/middleware/error_handler.py`, `api/services/job_manager.py` | `test_product_journey`, `test_phase5_repponator`, `test_rate_limit` | model missing or off, backend off, unknown repository, quota used up | verified after fixes | A failed job can show a raw error text |
| Responsive page, accessibility basics | `codeautopsy-web/src` | none (browser scripts, run by hand) | 6 pages in 2 themes and 2 widths: no overflow, no unnamed control, visible focus, no console error | verified (basics) | Low contrast of a small time stamp and an arrow in the help chat. No screen reader test |
| Security controls | `api/middleware/request_origin.py`, `api/auth.py`, `api/repo_paths.py` | `test_request_origin`, `test_security_repo_paths` | foreign pages and hosts, path tricks, wrong tokens | verified for local use | No login or limits per user |
| Deployment | `docker-compose.yml`, two Dockerfiles | the test suite inside the container | analysis, question, restart | verified on Docker Desktop | Not tried on a server |

## Problems found and fixed

| Problem | Effect | Severity |
|---|---|---|
| The parser's timeout used a signal that works only in the main thread | On Linux, macOS and in Docker **no source file was parsed**; the overview only said "partial" | blocker |
| `.env.example` contained a placeholder token | Following the setup steps, every analysis failed | blocker |
| The container could not reach Ollama; the web page called the wrong address | Docker setup did not answer questions | blocker for Docker |
| Any web page could send requests to the local API; host names were not checked | Foreign pages could start work or, with DNS rebinding, read answers | medium |
| Two identical jobs could start at the same moment | They broke each other's files | medium |
| A used-up GitHub quota made the job wait up to an hour in silence | Looked like a hang; a retry was refused | medium |
| The class named in a question was found without its code | Described the neighbouring class | medium |
| Repositories such as `foo.bar` and `foo_bar` shared one index | Could mix two repositories | medium |
| Deleting a repository left its vectors and cached answers | Code stayed on disk | medium |
| Unlimited question length; some invalid input gave an error 500 | Wasted resources, unclear errors | low |

## Documentation against code

Corrected: security notes, development guide (the model variable, `.env`, new variables), the fixed API address in three places, the testing overview, and the open problem in the earlier evaluation.

**Not corrected, because the file is protected:** `README.md` still says that `source venv/activate` works, describes the older story-centred product, and calls Docker a "one-command deployment". A replacement is in [PORTFOLIO_README_DRAFT.md](PORTFOLIO_README_DRAFT.md).
