# Testing strategy

Runner: `codeautopsy/venv/Scripts/python.exe -m pytest codeautopsy/tests` (config: `pytest.ini`).

## Principles
1. Regression test for every bug fixed.
2. Fixtures come from the **real producer** where a data contract is involved (round-trip), not hand-written JSON.
3. Expected numbers are computed from the input or by hand (documented in a comment), never copied from the code's own output.
4. Missing or wrong ground truth must produce *no score*, never a good score.
5. Model-backed metrics (NLI, BERTScore, RAGAS) are stubbed in unit tests that are about ground-truth handling.

## Phase tests
| File | Covers |
|---|---|
| `tests/test_phase0_graph.py` | `normalize_call_graph`, both graph loaders (NetworkX and fallback), agent graph tools, module/function shadowing, integration over the vendored snapshot, one **strict xfail** documenting the call-graph-builder duplicate-index defect |
| `tests/test_phase1a_metrics.py` | resolution metrics against a hand-computed fixture, validator tamper tests, real Tree-sitter parse end-to-end, evaluator ground-truth handling, golden verifier, shipped golden refs vs chunks of the vendored snapshot |
| `tests/test_phase1b_resolution.py` + `tests/repo_fixtures.py` | synthetic repositories with hand-written ground truth run through the real parse pipeline; precision/recall; per-rule and per-trap tests; symbol ids/determinism/overloads; schema versioning; diagram/story-context/chunk-loader/chunker consume schema 2 |
| `tests/test_phase1b_entrypoints.py` | genuine entry points per mechanism vs false-positive bait; evidence/explanation; console scripts; self-test downgrade |
| `python -m eval.resolution_benchmark <repo_key>...` | not a test: reproducible legacy-vs-1B comparison on a temp copy of an ingested repo, with `--samples N` for manual labelling |
| `tests/test_evidence_extractors.py` + `evidence_fixtures.py` + `evidence_heldout.py` | Phase 2: labelled precision/recall per category, traps, planted secrets, determinism, id stability, extractor isolation, hostile YAML/XML, proof that repository code is not executed |
| `tests/test_phase3_blueprint.py` + `blueprint_fixtures.py` | Phase 3: pinned ingestion against a fake GitHub whose branch moves, five complete golden blueprints, validator damage tests, determinism across processes, missing and outdated artifacts, atomic storage, job status, planted secrets |
| `tests/test_phase4_architecture.py` + `architecture_fixtures.py` | Phase 4: eight complete labelled diagrams, aggregation and expansion, flow boundaries, configuration versus running, integrity of every view in every state, damaged views, determinism, commit links, hostile labels, secrets, search, API errors without fallback |
| `tests/test_security_repo_paths.py` | traversal and symlink attacks on a real server with canary files, delete authorisation, deletion while the repository log is open |
| `tests/test_request_origin.py` | foreign host names and foreign pages are refused, request sizes are limited, error answers do not repeat the input |
| `tests/test_parse_timeout.py` | files are parsed in a worker thread as in the server, and a slow file is abandoned |
| `tests/test_rate_limit.py` | a used-up GitHub quota ends a job with a reason instead of a long wait |
| `tests/test_local_only_routing.py` | the configured model is the only one asked; Gemini requests, retries and error reasons with a fake server; the notice before the first cloud request; no usage statistics from libraries |
| `tests/test_help_chat.py` | backend Help endpoint with a fake provider, and a source scan: no `VITE_GROQ`, provider URL or `Authorization` header in the frontend |
| `tests/test_qa_citations.py` | citations come only from retrieved chunks; lines, snippet and links are omitted when they cannot be verified |
| `tests/test_code_facts.py` | exceptions, conditions and inheritance read from the syntax tree; the prompt that carries them; follow-ups such as "the opposite"; constants outside functions; when an unconfirmed answer is kept |
| `tests/test_language_symbols.py` | classes, methods, records and inline C++ methods are found in C++, TypeScript, JavaScript and Java |
| `tests/test_versions_and_names.py` | links to another branch or commit, replaced copies, deletion, jobs that exclude each other, the model status of the health check |
| `codeautopsy-web/tests/*.test.ts` | `npm test` (Node's own runner, Node 22.18 or later, no extra package): following a job through lost requests, repository addresses, source places |
| `codeautopsy-web/scripts/browser-check.mjs` | run by hand against `tests/browser_server.py`: report layout, browser history, claim → source navigation, Help chat traffic |
| `tests/itsdangerous_fixture.py` + `tests/fixtures/itsdangerous/` | pinned BSD-3 snapshot, so no test needs an ingested repository |
| older `test_phase1…6*.py` | pre-existing suites; all data goes to a temporary folder (`conftest.py`) |
| `TestRAGPipelineIntegration` in `test_phase4.py` + `tests/rag_fixtures.py` | real parse → chunk → embed → retrieve over a small fixture repository; fake LLM, no network. **Not covered:** the cross-encoder reranker and NLI guard are switched off |
| `tests/test_reranker_reliability.py` | the reranking path with a fake scorer: every score sign, ties, direction, invalid output, timeout, fusion, provenance, confidence |
| `tests/test_retrieval_benchmark.py` | the benchmark's metrics and label resolution |
| `eval/retrieval_benchmark.py` | run by hand: 40 labelled questions on a pinned second repository; see `docs/evaluation/RETRIEVAL_BENCHMARK.md` |
| `eval/rerank_eval.py` | run by hand: real cross-encoder on the pinned snapshot; Recall, MRR, nDCG, precision, stability, latency |

## Results
Record the date and command with every result you quote. The latest are in [CODEAUTOPSY_FINAL_PROJECT_CLOSURE.md](CODEAUTOPSY_FINAL_PROJECT_CLOSURE.md).

## Gaps
All tests passed on Windows while the parser read **no code at all on Linux, macOS and in Docker**: its timeout used a signal that only works in the main thread, and the server parses in a worker thread. No test did that, and nobody had run the container. Run the suite and one real analysis on Linux before a release.

Synthetic fixtures missed that a really ingested repository could not be deleted on Windows (its log file was still open). Run destructive paths once end to end on a disposable copy.

Labelled fixtures share their author's blind spots: in Phase 2 all of them passed while 0 of 234 `requests` calls were found in langchain_community. Check recall on third-party code with an independent method (a text search) before trusting a score.

Phase 3 repeated the lesson: reference validation and golden fixtures passed while 19 imports in langchain_community pointed at the wrong file. A short script using only Python's `ast` found them. Validation proves that references exist, not that they mean the right thing.

Phase 4: every data test passed while arrows ran behind boxes they did not belong to, so the picture claimed connections that the data did not contain. A diagram has to be looked at, and its geometry has to be tested (the layout counts such arrows; the browser check requires zero). Browser checks are run by hand, not by pytest; `codeautopsy-web/scripts/browser-check.mjs` covers the Story page.

No evaluation of stories, and none of architecture views against third-party ground truth beyond import arrows (Phase 7). Retrieval and answers were measured with real models: see `docs/evaluation/`.
