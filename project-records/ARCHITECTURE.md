# Architecture (as implemented)

## Layers
```
React frontend ──HTTP (REST, http://localhost:8000/api)──► FastAPI routers ──► pipeline modules ──► files under data/repos/<owner>__<repo>/
```
Jobs: long phases (parse, chunk, diagram, story) run as background jobs; state in SQLite (`data/jobs.db`).

## Pipeline and its artefacts
| Phase | Entry point | Writes |
|---|---|---|
| Ingest | `ingestion/file_fetcher.py` | `manifest.json`, `files/` |
| Parse | `parsing/parse_orchestrator.py::parse_repository` | `parsed/files/*.json`, `dependency_map.json`, `call_graph.json`, `entry_points.json`, `patterns.json`, `repository_evidence.json`, `repo_blueprint.json`, `parse_manifest.json` |
| Chunk + embed | `chunking/chunk_orchestrator.py` | `chunks/chunks.jsonl`, ChromaDB |
| RAG | `rag/rag_pipeline.py` | (answers) |
| Agent | `agent/traversal_orchestrator.py` | `traversal/` (consumed by nothing outside `agent/`) |
| Diagram | `diagram/mermaid_generator.py` | `diagram/` |
| Story | `story/repponator.py` | `story/story_output.json` |

## Static analysis (Phase 1B)
- Parsers: Tree-sitter for Python, JavaScript, TypeScript/TSX, Java, Go, Rust, C, C++ (`parsing/parser_registry.py`). 18 other languages in `config.SUPPORTED_EXTENSIONS` use the regex `GenericParser` (low fidelity; marked in `parse_errors`).
- **Import graph** (`parsing/dependency_builder.py`): file → file edges, heuristic path/stem resolution.
- **Symbols** (`parsing/symbols.py`): every function, method and class gets a deterministic id `<file>::<scope>.<name>` (e.g. `app/payment.py::PaymentService.charge`). `qualified_name` is kept for older consumers but is not unique across files.
- **Call sites** (`ParsedFunction.call_sites`, Python): per call — name, full chain (`self.store.save`), receiver, real line/column and source context; nested functions own their calls. `module_call_sites` holds import-time calls (`app = FastAPI()`).
- **Resolution** (`parsing/symbol_resolver.py`, called by `call_graph_builder.build_call_graph`): `ModuleIndex` maps dotted modules to files; `FileBindings` turns each file's imports (aliases, relative, star, re-exports) into name bindings; `Resolver` applies Python's lookup order and class rules (`self`/`cls`/`super()`/`Class.m`, inheritance). Each edge carries `status` (resolved/ambiguous/unresolved), `reason`, `basis` (`established` language fact vs `inferred` heuristic) and `evidence`. Ambiguous names list candidates and pick none.
- **Inference tier** (`basis=inferred`): receiver type from a single constructor assignment (`x = Store()`, `self.store = Store()` everywhere) or a parameter annotation; conflicting evidence disables it. A name no file explains but defined once repo-wide is also `inferred`.
- Legacy builder preserved verbatim in `parsing/legacy_call_graph.py` for baseline comparisons only.
- **Entry points** (`parsing/entry_point_finder.py`): evidence-weighted (`main_guard`, `framework_app`, `console_script`, `python_m_main`, `django_manage`, `main_function`, `server_listen`, `ui_mount` = 3; `route_decorator`, `cli_parser` = 2). No evidence → not reported; test/example locations capped to low; a module whose only strong evidence is a `__main__` guard but which other files import is `medium` (likely a self-test).
- These are static graphs, **not execution graphs**.

## Repository evidence (Phase 2)
`parsing/extractors/` runs at the end of `parse_repository` and writes `parsed/repository_evidence.json`: routes, database use, outgoing HTTP, messaging, infrastructure configuration and manifests, each finding with file, lines, Phase 1B symbol id, rule and fixed confidence. One syntax walk per file (`facts.py`) is shared by all extractors; `context.py` traces a receiver to its library; `engine.py` isolates failures, scrubs secrets and builds relationships. Contract, coverage and evaluation: [EVIDENCE.md](EVIDENCE.md).

## RepoBlueprint (Phase 3)
`blueprint/` runs last in `parse_repository`. It connects manifest, symbols, calls, imports, entry points and evidence into one validated document, `parsed/repo_blueprint.json`: components, entry points, data stores, external services, messaging, infrastructure and typed relationships that each cite evidence. Deterministic, no LLM. Ingestion pins every repository to a commit (`ingestion/snapshot.py`) so that evidence can name it. The architecture views read it; story and RAG do not yet. Schema, rules and evaluation: [REPO_BLUEPRINT.md](REPO_BLUEPRINT.md).

## Architecture views (Phase 4)
`architecture/` projects the blueprint into four views (components, system context, request flow, deployment) with evidence on every node and arrow; `integrity.py` checks each view before `api/routers/architecture.py` returns it. `codeautopsy-web/src/architecture/` lays them out and draws SVG without a diagram library. Views are computed on request and cached in memory. Rules, API, security and evaluation: [ARCHITECTURE_VIEWS.md](ARCHITECTURE_VIEWS.md).

## The call-graph data contract (Phase 0, extended in 1B)
Writer (`parsing/CallGraph` dataclass → `call_graph.json`), `schema_version: 2` (absent = 1):
`nodes`, `adjacency`, `reverse_adjacency` (qualified-name space, compatibility view where same-named functions in different files merge), `symbols`, `symbol_adjacency` (collision-free), `calls_extracted`, `builtin_calls_skipped`, and `edges: [{caller_qualified, callee_resolved, is_resolved, call_line, caller_symbol, callee_symbol, callee_chain, receiver, status, reason, basis, evidence, candidates, sites, line_exact, context, ...}]`.
Readers must go through `graph/call_graph_schema.normalize_call_graph(data, identity="qualified"|"symbol")`: resolved, de-duplicated edges plus `unresolved_edges` / `ambiguous_edges` counts. A `schema_version` newer than the reader supports raises `UnsupportedSchemaVersion`; `parse_repository` re-parses any cached output whose `schema_version` differs from `PARSER_SCHEMA_VERSION`. Consumers: `graph.KnowledgeGraph`, `graph.code_knowledge_graph.CodeKnowledgeGraph`, `agent/tools/graph_lookup.py`.

## Measurement (Phase 1A)
`parsing/resolution_metrics.py` computes call-resolution metrics for every parse and stores them under `resolution_metrics` in `parse_manifest.json` (see `DATA_FLOW.md`). Evaluation: `eval/rag_evaluator.py` + `eval/golden.jsonl`.

## Frontend
`App.tsx` selects a view from `?view=` (`hero | ingestion | architecture | workspace | story | academy`). `src/api/client.ts` holds all REST calls; `hooks/useJobPoller.ts` polls `GET /api/jobs/{id}`. The Academy (`src/academy/`) is static content rendered by `AcademyApp.tsx`; no network use.

## Planned (not implemented)
Evidence-backed stories (5), RAG integration (6), benchmark (7), production hardening (8). See `ENGINEERING_ROADMAP.md`.
