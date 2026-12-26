# Architecture decisions

Only decisions that were actually taken are recorded. Where an earlier rationale is not documented anywhere, it is marked *unknown* rather than invented.

## D-001 — Single reader-side schema for `call_graph.json` (Phase 0, 2026-12-06)
- **Context:** three readers each assumed a different layout from the writer's; two built empty graphs, one crashed.
- **Decision:** one adapter `graph/call_graph_schema.normalize_call_graph`; readers adapt to the writer, not the reverse.
- **Alternatives:** patch each reader; change the writer's format.
- **Consequences:** one place to test the contract; writer output (also used by diagram, story, API) untouched; extra normalisation cost per call (O(E)) if used in hot loops.

## D-002 — Unresolved calls are counted, not added as graph nodes/edges (Phase 0)
- **Why:** an unresolved target has no identity; placeholder nodes distort centrality and BFS.
- **Consequence:** the in-memory graph is a subset of the true call relation; `unresolved_edge_count` exposes the gap.

## D-003 — Keep legacy `functions`/`caller`/`callee` layout readable (Phase 0)
- **Why:** compatibility with old fixtures/exports. **Cost:** one extra code path (tested).

## D-004 — Do not rename the module `agent.tools.graph_lookup`; stop shadowing it (Phase 0)
- Package exports `lookup_relationships`; module keeps alias `graph_lookup` so existing `from agent.tools.graph_lookup import graph_lookup` imports work.

## D-005 — Measure before improving (Phase 1A)
- Parser behaviour is unchanged in 1A; `parsing/resolution_metrics.py` is a read-only observer. Reasons are reported only when provable, otherwise `unknown`.

## D-006 — "No ground truth, no score" in the evaluator (Phase 1A)
- Unlabeled questions are excluded from the metric they cannot support; the CI gate fails when no question is labeled or any question was skipped. Alternative (score 0.0 and keep in the average) was rejected because it dilutes labeled results.

## D-031 — Test isolation is enforced by the interpreter, not by convention (Phase 5)
- `CODEAUTOPSY_DATA_ROOT` moves every writable path (repos, jobs DB, vector store, caches); `tests/conftest.py` sets it to a temporary folder before `config` is imported and installs an audit hook (`sys.addaudithook`) that refuses writes, renames, deletions and SQLite connections under the real data folder before they happen. A refused write fails the run. Alternatives: monkeypatching paths per test (misses new code paths), cleaning up afterwards (the damage is already done). Cost: an audit hook on every file event during tests.

## D-032 — Module-level instances are typed only when the binding is certain (Phase 5)
- `name = Class()` at module level types `name` only if every module-level binding is the same constructor of a repository class and no function rebinds it; calls through it are **inferred** (`module_instance`). A package re-export that resolves wins over a same-named submodule. Rejected: name matching (`job_manager` → `JobManager`), return-type inference of factories (speculative). Parser schema 3 (`ParsedFile.module_bindings`).

## D-033 — Frontend requests link to routes only by method and full path, as inferred `calls_api` (Phase 5)
- Exactly one verified route must fit; a computed path segment fits only a route parameter; public hosts are never matched. Several fits → ambiguous list; none → unmatched list. The code names an address, not the process behind it, so the link is never established. The view builders get the request paths from the Phase 2 evidence file only when its digest equals the one the blueprint recorded (read in `registry.load_index`, not in the builders).

## D-034 — Claims are generated from facts; citations are never attached afterwards (Phase 5)
- Code turns the blueprint into numbered facts; the model writes claims that cite fact ids and never sees evidence ids. Alternative rejected: generate a narrative and then search for supporting evidence (it finds something for almost any sentence, and the sentence was written before the evidence was known).

## D-035 — Two checks with different jobs; the model check is not a proof (Phase 5)
- Layer A (deterministic) decides structure: ids, claim type vs provenance, names, numbers, intention language. Layer B (a second model call) judges support. Both run; only Layer A is deterministic. Layer B's behaviour is measured on a labelled set and in a reviewed sample. Partly supported claims are removed, not softened: in the first live run two deliberately wrong claims came back "partially supported".

## D-036 — Model failure gives a facts-only page and a failed job, never a narrative (Phase 5)
- The facts are useful without the model, so they are saved and shown, labelled "Facts only"; the job is marked failed so nothing reports success. A stored story from another blueprint or generator version is returned with `is_current: false` and reasons.

## D-037 — README technologies are compared with the code through a short fixed list (Phase 5)
- A technology named in the README but absent from the code (or only declared) becomes a discrepancy fact naming both sides. The list is hand-written to keep false matches low; unlisted technologies are not checked. Alternative rejected: let the model compare README and code (it tends to merge them).

## D-026 — Diagrams are projections built on the server (Phase 4)
- The frontend receives finished nodes and arrows and never reads the blueprint. Expanding a box is a request. Consequence: rules and evidence live in one tested place; the interface needs the backend for every step.

## D-027 — No fallback when the blueprint is missing or outdated (Phase 4)
- The API answers 409 and the interface offers to rebuild. Showing the old call-graph diagram instead would hide that its links are unverified.

## D-028 — Own layout and SVG instead of Mermaid or a graph library (Phase 4)
- **Context:** the frontend had no diagram library. In Mermaid, labels are part of the syntax, so repository text could inject markup; selection and expansion would need workarounds.
- **Decision:** about 400 lines of layered layout plus React SVG. Labels are text nodes.
- **Consequences:** no dependency and no markup to escape; layout quality on dense graphs is below that of ELK, which remains an option.

## D-029 — Ambiguity is listed, never drawn (Phase 4)
- `Canvas.connect` raises for ambiguous and unresolved references. Mixed evidence has its own state, and the number of inferred facts never upgrades it.

## D-030 — Blueprint schema 2 (Phase 4)
- **Context:** a flow has to say where it ends and why; schema 1 had only repository totals, and reading `call_graph.json` again was ruled out.
- **Decision:** `Symbol.unresolved_calls` and `library_calls`. They are not relationships. Supersedes the second half of D-024.

## D-020 — Ingestion resolves the branch to a commit once and verifies blob hashes (Phase 3)
- **Context:** tree and files were requested by branch name; a push in between mixed two versions, and evidence could not name a commit.
- **Decision:** one extra API request resolves the commit; everything else uses the SHA. If that request fails, ingestion continues and the snapshot is marked `unpinned`. Old manifests are never given a SHA afterwards.
- **Consequences:** old repositories must be ingested again to become reproducible. A file whose bytes do not match is skipped and reported.

## D-021 — The blueprint cites evidence by id; structural facts get their own id space (Phase 3)
- `ev_` ids are Phase 2's. Facts from other artifacts get `be_` ids. A relationship without evidence does not validate. Consequence: the evidence registry is the largest part of the file (12 MB for 1,154 files).

## D-022 — Equal names alone never create a blueprint relationship (Phase 3)
- **Context:** on this repository Phase 1B linked TypeScript calls to Python methods.
- **Decision:** name-only matches need an import (or a shared Go/Java package); the import graph's file-name guesses are resolved again by path. Rejections are counted.
- **Alternative not taken:** changing Phase 1B's fallback. It would change the input of diagram, RAG and agent, whose quality is unmeasured. Recorded as a follow-up.

## D-023 — No `service` component type (Phase 3)
- Static evidence shows routes, workers, UIs, packages and container builds. It does not show what is operated as a service. Components carry evidenced traits; `type` only summarises them.

## D-024 — Unresolved calls are counted, not listed (Phase 3)
- They are two thirds of all calls, mostly to libraries, and `call_graph.json` already lists them with reasons.

## D-025 — Empty `__init__.py` files are taken from the Git tree (Phase 3)
- **Context:** ingestion skips empty files, so the module index took most packages for plain directories, and `import redis` could mean a package's own `redis.py`.
- **Decision:** `package_dirs_of(manifest)` passes the known package directories to the resolver, the extractors and the blueprint. Parse output from before Phase 3 is parsed again once.

## D-014 — A separate evidence layer, not more fields on `ParsedFile` (Phase 2)
- **Context:** routes, queries and requests depend on call arguments and library identity, which the call-graph data does not keep.
- **Decision:** `facts.py` walks each file once into language-neutral facts; extractors match over those. **Alternatives:** one query set per extractor (six parses per file); keep Tree-sitter trees from Phase 1 (memory). **Consequence:** one extra parse per file (about 10-15 % of parse time).

## D-015 — A receiver must be traced to a library, otherwise nothing is claimed (Phase 2)
- Names and argument shapes are not evidence: `cache.get("/users")` is not a route. One exception, `ast_shape_only` (0.60): framework imported in the file, path-like argument, receiver unknown.

## D-016 — Observation and confidence are separate; confidence is a table lookup (Phase 2)
- "Declared" is certain and says nothing about use. Values order evidence strength; they are not calibrated.

## D-017 — Finding ids contain no line numbers (Phase 2)
- Needed for comparing commits later. **Consequence:** renaming a function changes the id; identical calls are numbered in source order.

## D-018 — Store pointers and hashes, not code (Phase 2)
- No SQL, snippets or exception text in the output; snippet hashes are over redacted text so they cannot confirm a guessed secret. Redaction runs again on everything before writing.

## D-019 — Infrastructure files are ingested through a narrow allow-list (Phase 2)
- Most YAML in repositories is test data or locales. **Consequence:** unusual locations are missed. `PyYAML` is now declared in requirements.txt; it was already installed through other packages.

## D-009 — Resolve calls from scope and imports, not from names (Phase 1B)
- **Context:** the legacy builder matched bare names repo-wide (and double-indexed module-level functions).
- **Decision:** `parsing/symbol_resolver.py` follows Python's lookup order and import bindings; ambiguity is preserved as `status=ambiguous` with candidates; the legacy builder is kept (`legacy_call_graph.py`) only as the measured baseline.
- **Alternatives:** patch the name index only (fixes the defect, keeps the guessing); use a full type checker (large dependency).
- **Consequences:** fewer wrong links, more `receiver_type_unknown`; import awareness is Python-only.

## D-010 — File-qualified symbol ids; qualified names kept as a compatibility view (Phase 1B)
- Ids are `<file>::<scope>.<name>`, deterministic; overload/redefinition duplicates get `#L<line>`, canonical keeps the plain id. Readers default to qualified-name identity so RAG/agent/diagram/chunking are unchanged; `identity="symbol"` is available for later phases.

## D-011 — Labelled inference tier (Phase 1B)
- A receiver type is inferred only from one unambiguous local fact (single constructor binding, annotation, `self.attr =` same constructor everywhere); the edge is marked `basis=inferred`. Chosen over silently resolving by method name (legacy behaviour) because `obj.append()` would link to any repo method named `append`.

## D-012 — Schema versioning (Phase 1B)
- `PARSER_SCHEMA_VERSION=2`; cached parses of another version are re-parsed; readers reject unknown future versions. Legacy fields keep their meaning so schema-1 readers still work on schema-2 files.

## D-013 — Entry points need evidence (Phase 1B)
- File names and "nobody imports me" are not evidence. The import graph is used only to downgrade a module whose sole strong evidence is a `__main__` guard (likely self-test).

## D-008 — Golden ground truth is identified by stable refs; chunk UUIDs are a snapshot (Phase 1A)
- **Context:** `chunk_id`s are regenerated by every chunking run. The pre-existing `test_phase3.py` re-chunks the real itsdangerous data, which invalidated the freshly populated golden IDs within minutes.
- **Decision:** `golden_chunk_refs` (`qualified_name|file:start-end|type[#sub]`) is the source of truth; `eval.rag_evaluator.resolve_golden_chunk_ids` maps it to current IDs at evaluation time (exactly one match required, otherwise a reported problem and fallback to the stored snapshot).
- **Alternative not taken (yet):** deterministic content-hash chunk IDs.
- **Side finding:** the older test suite mutates untracked `data/repos/*`; it should use a temporary data directory.

## D-007 — Academy built without new dependencies (this session)
- No router/highlighter/Mermaid dependency: `?view=` routing, a regex tokenizer and inline SVG/CSS diagrams. Reason: offline operation and no new dependencies were requirements.

## D-038 — Control flow is read by a parser, not left to the model
- **Context:** asked whether `TimestampSigner.validate` raises for a bad signature, `qwen2.5:3b` answered yes, although the code catches it and returns `False`. Three prompt wordings did not cure it; one that asked for quoted evidence first made the model repeat itself.
- **Decision:** `rag/code_facts.py` reads raised and caught exceptions, their conditions and the inheritance from Python's syntax tree. They are added to the prompt for the names in the question.
- **Limits:** Python only. An exception that comes out of a called function is not followed. What the tree does not settle is left out.

## D-039 — One short prompt instead of one persona and template per question type
- **Context:** the old templates were looked up under upper-case names while question types are lower case, so none was ever used. Their examples named functions that do not exist.
- **Decision:** one set of rules, one line per kind of question, and short answers. The temperature is 0, so the same question about the same code gives the same prompt and answer.

## D-040 — One stored copy per repository; another branch or commit replaces it
- **Context:** a link to another branch returned the first analysis and reported success.
- **Decision:** the link's branch or commit is resolved first. If the stored copy is another version, it is fetched again. The replaced copy is not served and is removed when the repository is deleted.
- **Alternative not taken:** several versions side by side. Every path, index and link is keyed by repository, so that would have been a much larger change.

## Unknown / undocumented
Original reasons for the first graph-loader layout and the 1.0-on-empty evaluator defaults are not recorded anywhere in the repository.
