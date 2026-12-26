# Repository evidence (Phase 2)

`codeautopsy/parsing/extractors/` turns an ingested repository into `parsed/repository_evidence.json`: a list of
*findings* (one observed fact each) and *relationships* between them and the Phase 1B symbols. It runs at the end of
`parse_repository`. Its consumer is RepoBlueprint ([REPO_BLUEPRINT.md](REPO_BLUEPRINT.md)).

**Principle:** record what the repository demonstrates. A declared dependency is not a use, a Dockerfile is not a
deployment, and an unknown value is `null`.

## Pipeline

```
ingested files
  ├─ source code ─► facts.py (one syntax walk per file) ─► context.py (origins, strings, symbols)
  │                                                          ├─ routes.py  databases.py  http_clients.py  messaging.py
  └─ configuration ─► yaml_reader.py / line readers ─────────┴─ infrastructure.py  manifests.py
                                                                        │
                        engine.py: isolation, scrubbing, ids, relationships, usage ladder, metrics
                                                                        ▼
                                                        parsed/repository_evidence.json
```

Ingestion fetches the configuration files through an allow-list (`config.get_infra_file_label`): `Dockerfile*`,
Compose files, `.github/workflows/*`, `.gitlab-ci.yml`, YAML below `k8s/ kubernetes/ kube/ manifests/ deploy*/ infra*/`,
and `requirements-*.txt` / `requirements/*.txt`. Repositories ingested before Phase 2 do not have them and must be
re-ingested; the output then carries the warning `no_infrastructure_files`.

## Document layout (`schema_version: 1`)

| Key | Content |
|---|---|
| `repository` | `owner`, `name`, `commit_sha` (the pinned commit; null for repositories ingested before Phase 3), `snapshot_id` (hash of all path + blob sha pairs) |
| `run` | timestamp and per-extractor milliseconds. **The only part that differs between two runs on the same files** |
| `extractors` | name, version, status (`ok` / `failed`), findings, files inspected |
| `findings` | one list per category, always all six: `api_route`, `database`, `external_http`, `messaging`, `infrastructure`, `dependency` |
| `relationships` | typed links (below) |
| `metrics` | counts by category, subtype, resolution, context; unsupported languages; warnings by kind |
| `coverage` | supported **and unsupported** patterns per extractor and framework |
| `confidence_rules` | every rule with its value and meaning |
| `warnings` | malformed, oversized, unsupported or dynamic inputs |

### Finding

| Field | Meaning |
|---|---|
| `id` | `ev_` + hash of category, subtype, technology, file, symbol, name, key attributes and an ordinal for identical ones. No line numbers, so edits elsewhere keep the id |
| `observation` | `declared` < `imported` < `initialized` < `operation`; `definition` (route, model, task); `configured` (infrastructure) |
| `rule`, `confidence` | the rule that applied and its fixed value |
| `provenance` | `ast`, `config` or `manifest` |
| `resolution` | `resolved`; `partial` (fact certain, a field unknown); `unresolved` (a reference has no definition); `ambiguous` |
| `source` | file, lines, `symbol_id` (Phase 1B) and `context`: `application`, `test` or `example`, from the path |
| `evidence` | pointers with a hash of the **redacted** source text; the text itself is not stored |

### Relationship types

`handled_by` (route → function), `reads_from` / `writes_to` / `uses_model` (function → operation / model), `calls_external`,
`enqueues`, `publishes_to`, `consumes`, `schedules`, `delivers_to` (producer → consumer over the same literal channel, always
`inferred`), `depends_on` (Compose), `built_from` (Docker stages), `has_job` / `needs` (CI), `routes_to` / `references` (Kubernetes).
A target that cannot be established is `null` with `resolution: "unresolved"`.

### Usage ladder

Each declared package gets `attributes.usage.level`: `declared_only`, `imported`, `initialized`, `operation`, or `unknown` (Maven
artifacts cannot be mapped to imports). Only files below the manifest's directory count, so two services of a monorepo
do not vouch for each other.

## Confidence policy

Values live in `policy.py`. They are a hand-chosen **ordering of evidence strength, not calibrated probabilities**.

| Rule | Value | When |
|---|---|---|
| `ast_import_resolved`, `ast_annotation` | 0.95 | traced to the library through imports, constructors or an imported annotation |
| `ast_typed_receiver` | 0.85 | library known from a declared parameter or field type |
| `ast_partial` | 0.80 | library certain, a key field computed at run time |
| `ast_shape_only` | 0.60 | right shape in a file importing the framework, receiver unknown |
| `config_parsed`, `manifest_parsed` | 0.95 | that it is configured / declared |
| `config_text` (Dockerfile), `manifest_text` (Gradle, setup.py) | 0.75 / 0.80 | read without a full grammar |
| `rel_same_literal` / `rel_unresolved` | 0.70 / 0.30 | inferred link / reference without target |

## How a receiver is identified

`RepoContext.origin(expr)` follows import → constructor → declared type → another file → the return value of a helper.
All assignments (and all returns) must agree; otherwise the origin is unknown and no library is claimed. Python imports
come from the Phase 1B resolver, so there is one interpretation of imports.

## Supported syntax

The authoritative table is the `coverage` attribute of each extractor, copied into every output. Summary:

| Extractor | Languages and frameworks | Notable gaps |
|---|---|---|
| routes | Python: FastAPI, Starlette, Flask, Quart, Django, DRF routers. JS/TS: Express, Fastify, Koa, NestJS. Java: Spring. Go: net/http, Gin, Echo, chi, gorilla/mux | class-based Flask views, `setGlobalPrefix`, RouterFunction DSL, routes built in loops |
| databases | Python: SQLAlchemy, SQLModel, Django ORM, sqlite3, aiosqlite, psycopg, asyncpg, PyMySQL, PyMongo, Motor, redis, ChromaDB. JS/TS: Prisma, TypeORM, Sequelize, Mongoose, pg, mysql, sqlite, mongodb, redis. Java: JDBC, Spring JDBC, JPA, Spring Data. Go: database/sql, sqlx, pgx, GORM, mongo. Rust: sqlx, Diesel writes | `instance.save()`, query-builder chains, `schema.prisma`, framework settings files |
| http_clients | Python: requests, httpx, aiohttp, urllib. JS/TS: fetch, axios, got, node http. Java: RestTemplate, WebClient, java.net.http, Feign. Go: net/http, resty. Rust: reqwest | vendor SDKs, URLs returned by helpers, `axios.defaults` |
| messaging | Celery, RQ, APScheduler, BackgroundTasks, Kafka clients, pika, Redis pub/sub, BullMQ, Bull, KafkaJS, amqplib, node-cron, Spring Kafka/AMQP/Scheduling, kafka-go, amqp091 | Celery canvas, SQS/SNS, sarama, NATS |
| infrastructure | Dockerfile, Compose, GitHub Actions, GitLab CI, Kubernetes | Helm, Kustomize, Terraform (not ingested) |
| manifests | requirements, pyproject, setup.cfg, literal setup.py, package.json, pom.xml, Gradle, go.mod, Cargo.toml | lockfiles (by design), parent POMs, version catalogs |

Other languages get no source-level extraction; they are counted in `metrics.source_files_unsupported_language`.

## Security

* Nothing from the repository is executed, imported, installed or evaluated. `setup.py` is read as a syntax tree.
* YAML is only *composed* into a node tree (no object construction) with node and depth limits; `pom.xml` with
  `DOCTYPE`/`ENTITY` is refused; files above 300 KB (config) / 500 KB (source) are skipped with a warning.
* Connection strings are reduced to scheme + `has_credentials`; URLs lose user info, query values and token-like path
  segments; environment variables and Kubernetes Secrets are recorded by name (Secrets also by key count).
* SQL text, code snippets and exception messages are never stored.
* `engine.py` passes every name and attribute through `redaction.scrub` before writing.

**Remaining risk:** redaction is pattern-based. A credential that looks like an ordinary word in an ordinary field (for
example a password used as a Compose service name) cannot be recognised.

## Evaluation

| Set | Labels | First run P / R | Now |
|---|---|---|---|
| Routes | 34 | 0.933 / 0.824 | 1.000 / 1.000 |
| Databases | 42 | 0.952 / 0.952 | 1.000 / 1.000 |
| HTTP, messaging, infrastructure, manifests | 22, 28, 15, 24 | 1.000 / 1.000 | 1.000 / 1.000 |
| Held-out repository (labelled before its first run) | 33 | 1.000 / 1.000 | 1.000 / 1.000 |

Fixtures: `tests/evidence_fixtures.py`, `tests/evidence_heldout.py`. Both were written by the author of the extractors, so these
numbers show the implementation does what was intended, **not** how it performs on arbitrary repositories. Two route
labels were corrected after the first run (Express joins to `/users/`; `exports.x = () => …` has no Phase 1B symbol).

Independent check on third-party code (no ground truth, so no precision/recall): count lines matching an unambiguous
pattern with a text search and see whether a finding covers them.

| Package | Pattern | Before | After the `ModuleIndex` fix |
|---|---|---|---|
| langchain_community (1,173 files) | `requests.<verb>(` | **0 / 234** | 234 / 234 |
| langchain_community | `create_engine(`, `sqlite3.connect(`, `httpx.Client(` | 25 / 25 | 25 / 25 |
| chromadb (186 files) | `add_api_route(` | 0 / 49 | 47 / 49 (the other two are `super()` forwarding) |

70 randomly sampled findings from these packages were read by hand: the library was right every time; one operation was
wrong (`query(X).delete()` reported as a read) and is now covered by a test.

## Performance

| Repository | Files | Existing parser | Evidence extraction | of which syntax walk |
|---|---|---|---|---|
| this project | 197 | ~18 s | 2.4 s | 1.9 s |
| chromadb | 186 | 14.3 s | 2.0 s | 1.3 s |
| langchain_community | 1,173 | 56.5 s | 7.7 s | 6.1 s |

The walk is a second Tree-sitter parse: the Phase 1 parser does not keep its trees. All six extractors share it.

## Adding a pattern

1. Library constructor, client or image: add a row to the table at the top of the extractor.
2. New shape: add a method, its `coverage` row (including what it does not handle) and bump `version`.
3. Add a labelled fixture **and a trap** that looks similar, then check recall on code you did not write.
