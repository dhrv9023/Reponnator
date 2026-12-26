# Engineering roadmap and status

Rule: a phase is **Implemented** only when its code is in the repo, its tests have run, and its Academy page was written from the real code. A documentation page alone is not implementation.

| Phase | Subject | Status | Needs |
|---|---|---|---|
| 0 | Graph infrastructure repair | **Implemented** (2026-12-06) | — |
| 1A | Metrics and evaluation baseline | **Implemented** (2026-12-06) | 0 |
| 1B | Symbol resolution, entry points | **Implemented** (2026-12-06) | 1A |
| 2 | Repository evidence extraction | **Implemented** (2026-12-14) | 1B |
| 3 | Pinned snapshots and RepoBlueprint | **Implemented** (2026-12-14) | 2 |
| 4 | Architecture reconstruction and interactive views | **Implemented** (2026-12-17) | 3 |
| 5 | Evidence-backed Repponator stories | Planned | 3 |
| 6 | RAG integration | Planned | 3 (+7 for measurement) |
| 7 | Automated evaluation and quality gates | Planned | 1A, 3 |
| 8 | Production hardening and AI infrastructure | Planned | 7 |

## Measured results (same snapshot, temp copy, `python -m eval.resolution_benchmark`)
| Repo | Phase 1A | Phase 1B | established / inferred / ambiguous |
|---|---|---|---|
| itsdangerous | 69 / 259 = 26.6 % | 110 / 262 = 42.0 % | 81 / 29 / 0 |
| CodeAutopsy | 988 / 4040 = 24.5 % | 1361 / 4263 = 31.9 % | 1159 / 202 / 10 |

The counting unit changed slightly (1A: distinct bare name per function; 1B: distinct call expression per function), so compare pairs too: distinct resolved caller→callee pairs (qualified space) 69→109 and 948→1306; vs 1A: itsdangerous kept 33 / lost 36 / gained 76, CodeAutopsy kept 754 / lost 194 / gained 552. Labelled synthetic repo: legacy precision 0.647 / recall 0.423; Phase 1B 1.000 / 1.000 (established-only 1.000 / 0.846). All 36 lost itsdangerous pairs were labelled by hand: 18 wrong legacy links, 12 pytest-fixture calls, 2 Protocol targets, 4 genuinely lost true edges. 28 sampled inferred edges: 28 correct (small sample).

After Phase 2's `ModuleIndex` fix (a package's own `requests.py` no longer captures `import requests`): itsdangerous unchanged; CodeAutopsy 1364 / 4263 = 32.0 %, ambiguous 7.

Phase 2 results, coverage and evaluation: [EVIDENCE.md](../EVIDENCE.md).

Phase 3 schema, rules and evaluation: [REPO_BLUEPRINT.md](../REPO_BLUEPRINT.md).

Phase 4 views, rules and evaluation: [ARCHITECTURE_VIEWS.md](../ARCHITECTURE_VIEWS.md).

## Retrieval benchmark, Step 2 (before Phase 6)

Module-level and class-field chunks are indexed and evidence is scored on exact source lines. Development results
are in `IDENTIFIER_RETRIEVAL.md`. The held-out set is not frozen or run; it waits for human label review
(`HELDOUT_EVALUATION.md`). Next retrieval gap: indexed evidence that never becomes a candidate.

## Known limitations carried forward
- **Release blockers:** the unauthenticated, unvalidated `DELETE /api/repos/{repo_key}` and the Groq key in the browser bundle (both described below). Phase 4 did not touch them.
- Request flows stop at objects of unknown type, often module-level instances such as `job_manager`; resolving those in Phase 1B would improve them most.
- Story and RAG do not use the blueprint yet (Phases 5 and 6). The old file graph in the Q&A workspace still draws raw call-graph links and says so.
- Repositories ingested before Phase 3 have no commit SHA and stay `legacy_unpinned` until they are ingested again with `--force`.
- Phase 1B's name-only fallback links calls across languages (a TypeScript `console.warn` to a Python method `warn`). The blueprint rejects such links; `call_graph.json` and its consumers (diagram, RAG, agent) still contain them.
- `parsed/files/` is keyed by blob SHA, so files with identical content overwrite each other. The blueprint recovers them; chunking, diagram and story see only one.
- Repositories ingested before Phase 2 must be re-ingested to include Docker/CI/Kubernetes files. Manifests deeper than one directory and anything under `packages/` are not ingested.
- Security follow-up (found by the Phase 2 extractor): the browser-side Groq call is fixed; the Help chat goes through `/api/help/ask`.
- Call resolution is partial (32–42 %): the rest is mostly library/builtin-type receivers (`receiver_type_unknown`, `external_import`). Import-aware resolution is Python-only; other languages get same-file + unique-name (`inferred`) only. No flow-sensitive typing (loop variables, reassignment), no pytest-fixture modelling.
- The Phase 1B effect on RAG/diagram/story quality is **unmeasured** (their code was not changed).
- Security: the delete traversal and the browser-side key are fixed with regression tests; see [SECURITY.md](../../docs/SECURITY.md) for open risks. Not production-ready.
- Entry points: Dockerfile `CMD`, shell scripts and config-driven starters are not detected; 15 library modules in this repo are reported `medium` because their only evidence is a `__main__` self-test block.
- The story context builder reads decorator text for routes but the parser stores decorators without arguments, so its "HTTP routes" clue is effectively empty (found while working on entry points; out of scope here).
- Retrieval evaluation has **not been run** (needs embedding models and an LLM); no Recall@5 baseline exists yet.
- Golden dataset: 1 repository, 5 questions. Chunk UUIDs regenerate on every chunking run (the older `test_phase3.py` re-chunks real data); golden truth therefore lives in stable `golden_chunk_refs`.
- Security follow-up (separate from this work, not tested): `DELETE /api/repos/{repo_key}` joins an unsanitised path parameter to `DATA_DIR` and has no authentication. Recommended safe test: unit-test the router against a temporary `DATA_DIR` with keys `..`, `../x`, absolute paths and `a/b`; never run it against real data.
- Stale RUNNING jobs after a crash: no startup reconciliation found.

## Per-phase documentation duty
For every phase: update source docstrings, the phase's Academy page (`codeautopsy-web/src/academy/content/`), this file, `TESTING_STRATEGY.md`, and `DECISIONS.md`; flip `status` in the Academy page only when the code exists.
