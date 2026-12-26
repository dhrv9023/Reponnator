# RepoBlueprint (Phase 3)

`parsed/repo_blueprint.json` is one validated document that connects what ingestion, the parser, symbol resolution (1B) and
the evidence extractors (2) found about a repository. Code: `codeautopsy/blueprint/`. Its first consumer is the
set of [architecture views](ARCHITECTURE_VIEWS.md) (Phase 4); stories and RAG are Phases 5 and 6.

**Principle:** every relationship cites evidence, and what is not known is written down as not known. The builder links and
normalises existing facts. It uses no LLM, no network and no execution.

```python
from blueprint import load_blueprint
bp = load_blueprint(Path("data/repos/acme__shop"))      # refuses outdated, damaged or other-version files
bp.describe_evidence(bp.relationships[0].evidence_ids[0])
```

## Build

```
manifest.json ─ call_graph.json ─ parse_manifest.json        required
dependency_map.json ─ entry_points.json ─ repository_evidence.json ─ parsed/files/     optional: missing → "partial"
        │
   sources.py      version check, same-content check
   components.py   boundaries            imports.py   import paths → files
   builder.py      entities, relationships, completeness      registry.py   ids, rules, evidence references
   validator.py    re-reads the artifacts and checks every reference
   store.py        temporary file + atomic rename
        ▼
parsed/repo_blueprint.json
```

It is the last step of `parse_repository`. If it fails, the parse output stays usable, `parse_manifest.blueprint_summary.status`
is `failed`, the API job is marked failed with the reason and the CLI exits with an error. The next run retries only this step.
Parse output from before Phase 3 is parsed again once.

## Snapshot identity

`ingestion/snapshot.py` defines the `snapshot` object of `manifest.json`.

| Status | Meaning |
|---|---|
| `pinned` | The branch was resolved to a commit once. The tree was requested by tree SHA and every file by commit SHA. The downloaded bytes of each stored file were hashed and equal the blob SHA in the tree |
| `unpinned` | The commit could not be resolved; files were requested by branch name. `commit_sha` is null |
| `legacy_unpinned` | Ingested before Phase 3. Not repaired by looking up today's commit: the branch may have moved. Re-ingest with `--force` |

`bp.reproducible` is true only for `pinned`. Files are stored with line endings normalised and the BOM removed, so hashing a stored file
need not give its blob SHA; the check runs before normalisation. The size limit is applied in path order, so the same commit keeps the same files.

## Content

| Part | Notes |
|---|---|
| `snapshot`, `content_fingerprint`, `analyzer_versions`, `sources` | what was analysed, by which versions; per artifact: status, schema version, digest |
| `completeness` | see below |
| `inventory` | languages, frameworks, runtimes, dependencies (with the Phase 2 usage ladder), files |
| `components` | below |
| `entry_points` | Phase 1B candidates and Phase 2 routes, tasks, schedules, consumers. `verification` is `verified` or `candidate`; weak candidates are never promoted |
| `data_stores`, `brokers` | use of one client library by one project, with evidence per rung (`declared`, `initialized`, `operation`, `definition`) |
| `external_services` | `scope: external` only if the host was read from code; otherwise `unknown`, or `internal` (localhost, private, Compose/Kubernetes service name, relative URL) |
| `channels` | producers and consumers matched by the same literal name: `link: inferred`; one side missing: `unresolved` |
| `infrastructure` | `status: configured`, `runtime: not_observed`, always |
| `symbols` | Phase 1B ids, unchanged |
| `relationships` | below |
| `unknowns` | computed hosts, unnamed queues, unparsed files, unclassified components ... |
| `evidence` | every reference that anything cites |

Ids: the table at the top of `blueprint/models.py`. No UUIDs, no line numbers in ids.

External systems, dependencies and component roles come from application code only. Findings in tests and examples are counted in
`completeness.findings.outside_application_code`. Symbols, calls and imports of tests are included; `files[].context` tells them apart.

### Evidence references

* `ev_…` — a Phase 2 finding, same id.
* `be_…` — a record of another artifact (call edge, import statement, entry-point record, class definition, existence of a file). The id is a
  hash of (artifact, record id). The schema rejects a `be_` id that claims to come from `repository_evidence.json` and the reverse.

A reference stores artifact, record id, file, lines, rule, provenance and confidence. Schema version and commit are stored once, in `sources` and
`snapshot`; `describe_evidence` joins them. Symbols and files have no reference of their own: their id *is* the key in
`call_graph.json` and `manifest.json`.

### Relationships

`contains, imports, depends_on, calls, inherits, serves_route, mounts, reads_from, writes_to, connects_to, calls_external, publishes_to,
consumes_from, enqueues, schedules, configured_by, built_from` — meanings in `blueprint/models.py`, allowed ends in `blueprint/validator.py`.

| Resolution | Target |
|---|---|
| `established` | one target, from a language rule or an explicit configuration |
| `inferred` | one target, from a labelled heuristic |
| `ambiguous` | no target; at least two `candidates` |
| `unresolved` | no target; the reference exists, its definition does not |

Several findings for the same link become one relationship that cites all of them, with the strongest one's confidence. Unresolved *calls* are
not relationships: since schema 2 each symbol lists its own (`unresolved_calls`: name, reason, line), and `completeness.calls` has the totals.

**Equal names are not a relationship.** Phase 1B's last resort links a call to the only definition with that name anywhere, even
across languages, and the import graph falls back to "the only file with that name". The blueprint uses such a call only if the
caller's file imports the defining file (or shares its Go/Java package), resolves imports again by path, and counts what it rejected
(`calls.name_only_rejected`, `imports.rejected_name_guesses`). For languages other than Python a same-file match is `inferred`, because the
receiver of the call was not checked.

## Component rules

1. `.` is always a component.
2. A directory is a **project** if application source code lies below it and it has its own package manifest, is a Compose build context, or has its own
   `requirements.txt` or `Dockerfile`. Manifests in test, example and documentation directories do not count. A nested `requirements.txt` is not downloaded, but its existence is known
   from the Git tree.
3. Inside a project, the first directories that directly hold source files become `package` (Python `__init__.py`, Go, Java) or `module_group`.
   If there is only one, its subdirectories do too. Deeper levels, hidden directories and test directories do not.

Projects get a type from their **traits**, each with evidence: `http_api`, `ui`, `worker`, `cli`, `packaged`, `containerized`.

| Observed | Type |
|---|---|
| exactly one of `http_api` / `ui` / `worker` | `backend` / `frontend` / `worker` |
| two or more of them | `application` |
| none, contains other projects | `repository` |
| only `cli` | `cli`, with a warning if it is also a package |
| a web or UI framework is imported, but no route or mount was found | `unknown` |
| something else starts execution | `application` |
| package manifest, nothing starts execution | `library` (inferred, 0.70) |
| otherwise | `unknown` |

There is no type `service`: nothing in the source separates a service from a backend that a Compose file builds. `responsibility` is the first
paragraph of the package docstring, quoted and redacted, or null.

## Completeness

`status` is `complete` if every stage finished on everything it supports, otherwise `partial` with `reasons`. It says nothing about how many calls were resolved
(`calls`), what is out of reach by design (`limitations`) or whether a commit is known (`reproducible`). There is no overall score.

## Determinism and staleness

`content_hash` covers everything except the generation time, the ingestion time, the name under which the commit was requested and the artifact digests.
Same commit and analyzer versions → same hash. `load_blueprint` recomputes the hash and compares the artifact digests.

## Validation

Pydantic checks shape (unknown keys are errors). `validator.py` re-reads the artifacts and checks that evidence ids and their findings exist, symbols
and their lines equal the call graph, files belong to the snapshot, line ranges fit, relationship ends exist and have an allowed kind, ids are unique,
parents form a tree, and the counts are right. A blueprint with an issue is not written. It proves that references are sound, **not that
the interpretation is right**; that is what the golden fixtures and the checks below are for.

## Evaluation (2026-12-14)

* **Golden fixtures:** five synthetic repositories with complete expectations written before the first run. First run: 4 of 5 equal. The fifth differed in one
  label, which was wrong (Phase 1B names no handler for a `main()` nobody calls) and was corrected. Builder and fixtures have the same author, so this is not a real-world accuracy figure.
* **Independent check:** a script using only Python's `ast` and path lookups computed local imports and base classes.

| Repository | Imports: both / independent / blueprint | Base classes: both / independent / blueprint |
|---|---|---|
| this project | 515 / 515 / 515 | 61 / 61 / 62 |
| chromadb | 616 / 616 / 616 | 168 / 168 / 177 |
| langchain_community | 1838 / 1838 / 1838 | 298 / 298 / 305 |
| itsdangerous | 32 / 32 / 36 | 18 / 18 / 22 |

  Nothing was missed. The surplus entries that were read are correct and beyond the simple checker (`module.Class` bases, classes defined inside functions, imports between test files).
* **Found this way and fixed:** a server "detected" inside a tutorial string; TypeScript calls linked to Python methods of the same name; `import redis` resolved to a package's own
  `redis.py` because its empty `__init__.py` is not downloaded (19 wrong imports in langchain_community).
* **Live ingestion** of `pallets/itsdangerous` twice: 21 of 21 files requested by commit SHA and verified, SHA equal to `git ls-remote`, identical `content_hash`.

## Performance (one run each, Windows laptop)

| Repository | Files | Ingest → blueprint, without download | Load + build | Validate | Size |
|---|---|---|---|---|---|
| itsdangerous | 17 | 1.0 s | 0.06 s | 0.01 s | 0.3 MB |
| this project | 219 | 28 s | 0.9 s | 0.2 s | 4.2 MB |
| chromadb | 175 | 20 s | 1.1 s | 0.1 s | 4.1 MB |
| langchain_community | 1,154 | 76 s | 3.6 s | 0.4 s | 12.4 MB |

## Schema changes

| Version | Change |
|---|---|
| 1 | Phase 3 |
| 2 | Phase 4: `Symbol.unresolved_calls`, `Symbol.library_calls`. Needed to say where a request flow stops and why |

Bump `BLUEPRINT_SCHEMA_VERSION` when a reader of the old layout would be misled; the loader then rejects old files and the next parse rebuilds them. Adding a rule or an
extractor needs no bump: `analyzer_versions` and `confidence_rules` travel with the document.

## Known limitations

* Call and class resolution across files is Python-only. `@/alias` imports (tsconfig paths) and Rust paths are unresolved.
* A frontend that calls `/api/...` and the backend that serves it are not linked; the code does not say they belong together.
* A data store is the use of a client, not a server. Two projects using PostgreSQL get two entries.
* The same queue name in two unrelated applications of one repository would be linked (`inferred`).
* A UI framework without `createRoot`/`createApp` (Next.js, for example) leaves the component `unknown`.
* The parser keeps one record per blob SHA, so identical files overwrite each other in `parsed/files/`. The blueprint recovers them; chunking and stories do not.
* Confidence values are a hand-chosen order, not probabilities.
