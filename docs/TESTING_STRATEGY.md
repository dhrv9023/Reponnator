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
| `tests/test_phase0_graph.py` | `normalize_call_graph`, both graph loaders (NetworkX and fallback), agent graph tools, module/function shadowing, real-data integration (skipped if data absent), one **strict xfail** documenting the call-graph-builder duplicate-index defect |
| `tests/test_phase1a_metrics.py` | resolution metrics against a hand-computed fixture, validator tamper tests, real Tree-sitter parse end-to-end, evaluator ground-truth handling, golden verifier, shipped golden IDs vs real chunks (skipped if data absent) |
| `tests/test_phase1b_resolution.py` + `tests/repo_fixtures.py` | synthetic repositories with hand-written ground truth run through the real parse pipeline; precision/recall; per-rule and per-trap tests; symbol ids/determinism/overloads; schema versioning; diagram/story-context/chunk-loader/chunker consume schema 2 |
| `tests/test_phase1b_entrypoints.py` | genuine entry points per mechanism vs false-positive bait; evidence/explanation; console scripts; self-test downgrade |
| `python -m eval.resolution_benchmark <repo_key>...` | not a test: reproducible legacy-vs-1B comparison on a temp copy of an ingested repo, with `--samples N` for manual labelling |
| `tests/test_evidence_extractors.py` + `evidence_fixtures.py` + `evidence_heldout.py` | Phase 2: labelled precision/recall per category, traps, planted secrets, determinism, id stability, extractor isolation, hostile YAML/XML, proof that repository code is not executed |
| `tests/test_phase3_blueprint.py` + `blueprint_fixtures.py` | Phase 3: pinned ingestion against a fake GitHub whose branch moves, five complete golden blueprints, validator damage tests, determinism across processes, missing and outdated artifacts, atomic storage, job status, planted secrets |
| `tests/test_phase4_architecture.py` + `architecture_fixtures.py` | Phase 4: eight complete labelled diagrams, aggregation and expansion, flow boundaries, configuration versus running, integrity of every view in every state, damaged views, determinism, commit links, hostile labels, secrets, search, API errors without fallback |
| older `test_phase1…6*.py` | pre-existing suites. **Caveat:** `test_phase3.py` re-chunks the real `data/repos/pallets__itsdangerous` (regenerating chunk UUIDs) and `TestRAGPipelineIntegration` in `test_phase4.py` makes live Gemini calls and hangs without network/API access. The three integration tests in `test_phase2.py` re-parsed the real itsdangerous folder until 2026-12-14; they now use a temporary copy |

## Results
Record the date and command with every result you quote. See `ENGINEERING_ROADMAP.md` and the Academy pages for the latest verified numbers.

## Gaps
Labelled fixtures share their author's blind spots: in Phase 2 all of them passed while 0 of 234 `requests` calls were found in langchain_community. Check recall on third-party code with an independent method (a text search) before trusting a score.

Phase 3 repeated the lesson: reference validation and golden fixtures passed while 19 imports in langchain_community pointed at the wrong file. A short script using only Python's `ast` found them. Validation proves that references exist, not that they mean the right thing.

Phase 4: every data test passed while arrows ran behind boxes they did not belong to, so the picture claimed connections that the data did not contain. A diagram has to be looked at, and its geometry has to be tested (the layout counts such arrows; the browser check requires zero). The browser checks are scripts run by hand, not part of the repository's test suite.

No evaluation of stories, and none of architecture views against third-party ground truth beyond import arrows (Phase 7). RAG retrieval metrics have never been executed on real models.
