# Architecture views (Phase 4)

Four interactive diagrams of a repository, each a deterministic projection of the validated [RepoBlueprint](REPO_BLUEPRINT.md).

```
RepoBlueprint ─► view builder ─► View (nodes, arrows, evidence, uncertainties) ─► GET /api/architecture ─► React/SVG
                 codeautopsy/architecture/                                         api/routers/architecture.py   codeautopsy-web/src/architecture/
```

**Principle:** a view may leave something out, and says so. It never adds anything. No builder reads `call_graph.json`, a README or a model.

## The views

| View | Question | Nodes | Not claimed |
|---|---|---|---|
| Components (default) | How is the code divided, what depends on what? | blueprint components, files, systems | that a folder is a service |
| System context | What does the application interact with? | projects, incoming interfaces, data stores, queues, external hosts, configured third-party services | who calls an interface; that a configured `postgres` is the database seen in code |
| Request flow | What can one entry point reach? | entry point, functions, systems | that this is what runs, or in which order |
| Deployment | What do configuration files describe? | images, services, networks, volumes, Kubernetes resources; CI in a separate layer | that anything is deployed |

## View model (`architecture/models.py`)

* **Node:** id, label, kind, category (colour), parent group, `expandable`, facts, sources, symbols, evidence ids, provenance, resolution, confidence, strength in words.
* **Edge:** ends, label, `parts` (type, resolution, rule, why, count), relationship ids, evidence ids, resolution, confidence.
* **Uncertainty:** ambiguous, unresolved and unknown references, with candidates and the node they belong to.
* **Meta:** repository, snapshot, blueprint hash and schema, the statement shown above the diagram, warnings, what was omitted.

`integrity.py` checks every view against the blueprint before it is returned and refuses it on any contradiction: unknown evidence, symbol or relationship, missing ends, an arrow made from an
ambiguous relationship, an inferred part that is hidden, a link that does not name the verified commit.

### Certainty

| Arrow | Meaning |
|---|---|
| solid | every supporting fact is established |
| dash-dot (`mixed`) | at least one is established, others are inferred; the details list them separately |
| dashed | only inferred facts, however many |
| no arrow | ambiguous or unresolved: listed under "Not established" |

Confidence is an order of evidence kinds. The interface says "Strong source evidence", "Supported inference" and so on. The number appears only beside each evidence record, with that explanation. Percentages are never shown.

## Rules

**Components.** `expanded` decides what is visible. A closed component stands for everything below it. An open one is a frame around its sub-components, or around its files when it has none. Relationships between files are lifted to
the two visible boxes that contain the ends, with all their evidence; those inside one box are not drawn. By default whole levels are opened until at least two components are visible.

**Aggregation.** One arrow per pair of boxes and direction. `parts` keeps each combination of type, resolution and rule.

**Systems.** A data store, queue or host gets a node only if its use was observed in application code. Declared or merely imported clients are named in "Not drawn".

**Flow.** Drawn are the handler, what it calls directly, and every function on a path to a system. Other calls are counted on the function and appear when it is opened. Calls are sorted by the line they are written on (Python only).
Producer and consumer of a queue are joined by an inferred arrow, because only the literal name links them. An unresolved call ends the path and is listed with its reason, unless the evidence extractors identified it as use of a system.

**Deployment.** One frame per file. A source component is linked to a Compose service or Dockerfile only by an explicit build context or directory.

**Limits.** More than 8 systems of one kind share one node until opened (then up to 60). An opened component shows its 40 most connected files, a flow 45 functions. The rest sits in a "more" node that keeps its arrows, and the details say how many.

## Schema change in the blueprint

Schema 2 adds `Symbol.unresolved_calls` (name, reason, line) and `library_calls`. Schema 1 had only totals per repository, so a flow could not say where a path stops or why. These are not relationships. Schema 1 files are rejected and rebuilt by the next parse.

## API

| Request | Answer |
|---|---|
| `GET /api/architecture/{repo_key}?view=components\|context\|flow\|deployment` | one view. `expanded` (repeatable), `entry` (flow), `layer=runtime\|automation` (deployment) |
| `GET …/evidence?view=…&item=<node or edge>&offset=&limit=` | all evidence of one item, strongest first; send the same view parameters |
| `GET …/source?evidence=<id>` | the cited lines with three lines of context, redacted |
| `GET …/search?q=` | hits with the view, the expansion and the node that show them |

Views carry 8 evidence records per item and the totals. Errors: 404 for an unknown repository or item; **409 when there is no usable blueprint**, with the advice to parse again. There is no fallback to the old diagram, and nothing is written by a GET.
`/api/diagram` is unchanged; it still draws file links from the raw call graph, and the Q&A workspace that shows it says so.

Built views are cached in memory under (blueprint hash, view version, parameters); blueprints as long as none of their files changes.

## Snapshots

Only a `pinned` snapshot gets GitHub links, always `…/blob/<commit>/<path>#L10-L12`. Other repositories show a banner and no links.

## Security

* Labels are untrusted. The server removes control and text-direction characters and limits the length; React renders them as text. No HTML, Mermaid or other diagram language is generated, so there is no markup to inject into. (The frontend never used the Mermaid library; the old workspace reads arrows out of Mermaid text.)
* Repository keys must match `owner__repo` without separators and resolve to a direct child of the data folder.
* Source excerpts are requested by evidence id, never by path, limited to 60 lines and passed through `redact_text`. Redaction is pattern-based.
* Repository deletion and the Help chat key, earlier release blockers, are fixed; open risks are in [SECURITY.md](../docs/SECURITY.md). Still not ready for public deployment.

## Drawing (`src/architecture/layout.ts`)

A nested layered layout written for this project. React Flow, dagre or ELK would each add a dependency; the need is limited to nested boxes, layers and pan/zoom, about 400 lines. Both reading directions are computed and the one that can be shown larger wins.
Arrows are led around boxes they do not belong to: the first version let them pass behind, and the frontend box looked connected to a database it never uses. Labels that would cover something appear on hover.

## Evaluation (2026-12-17)

* **Labelled views:** 8 diagrams of 5 repositories, every node and arrow written down before the first run. First run: 36 of 36 arrows with the right state and none extra; 44 of 45 nodes, none extra; 2 of 12 frames were named differently. All three differences were wrong labels and were corrected, so the suite now reads 44/44 and 36/36. Builder and labels have one author: this shows that the rules are implemented, not how well they fit other repositories.
* **Evidence:** every node and arrow of every view in every expansion state cites existing evidence.
* **Independent check:** import arrows between packages, recomputed with Python's `ast` and path lookups only.

| Repository | Script | View | Both | Same number of file pairs |
|---|---|---|---|---|
| this project | 48 | 48 | 48 | 48 |
| langchain_community | 60 | 60 | 60 | 60 |

* **Browser:** 108 checks in headless Chrome against the real API: every control, keyboard, both themes, 390 px width, hostile labels, missing and outdated blueprints, backend offline. In the 9 views measured no arrow passes behind a foreign box.

| Request (one run, local) | this project (213 source files) | langchain_community (1,154) |
|---|---|---|
| blueprint load, first request only | 0.3 s | 0.9 s |
| components / context / flow | 0.07 / 0.05 / 0.03 s | 0.74 / 0.18 / 0.02 s |
| response size, components | 62 kB | 607 kB |
| until the browser has drawn it | | 2.0 s |

## Known limitations

* A view is as complete as the blueprint. In this project 64 % of calls have no known target, so flows end early, often at module-level instances such as `job_manager`.
* For that reason only 1 of this project's 21 API routes (`POST /api/qa`) reaches a system in the flow view. The component and context views show the database connection.
* Calls made while a module is imported are not in the call graph. Entry points without a handler function show only directly used systems and routers.
* Frontend requests to `/api/…` are not linked to the backend that serves them.
* Lines, and so the order of calls, are exact for Python only.
* Views with more than about 100 arrows are dense; selecting a box dims everything else.
* Two clients of the same database are two nodes.


## Overview, Key Files and file inspector

Three further endpoints present the same blueprint without drawing a graph.  They are projections too: no analysis, no model.

| Endpoint | Module | Answers |
|---|---|---|
| `GET /api/architecture/{repo}/overview` | `architecture/overview.py` | How is this repository built: introduction, technology signature, system structure, core-files preview, observations |
| `GET /api/architecture/{repo}/key-files` | `architecture/keyfiles.py` | Which files make it work: paged index with `q`, `role`, `sort`, `offset`, `limit`, `everything` |
| `GET /api/architecture/{repo}/file?path=` | `architecture/keyfiles.py` | One file: roles and reasons, symbols, redacted excerpt, neighbouring files, evidence |

The response shapes are in `architecture/page_models.py` (`extra="forbid"`; a test compares every builder with them).

**Technologies** are listed only with evidence and keep the blueprint's `usage_level` apart: declared, imported, initialized, used in an operation.
Infrastructure is "configured, not observed running".  A dependency that names the client of a data store or broker is merged into that entry.

**Roles of a file** need a blueprint fact: entry point, verified route, `mounts`, data-store usage evidence, external-service calling symbol, broker or
channel, infrastructure file, manifest evidence, or an established `calls` path of at most three steps from an entry handler.  `ROLES` fixes the tier of each
role.  Order: tier, helper scripts after application code (`support.HELPER_DIRS`), number of evidenced roles, path.  Size and connection counts are never used.
Business logic and application state are not assigned, because the blueprint holds no evidence that identifies them.

**Caching.**  Derived pages are kept in `Index.memo`, which lives and dies with the `Index` (rebuilt when any blueprint input changes).
**Safety.**  `file` accepts only paths present in the analysis, reads below `files/`, and redacts the excerpt.  `role` is validated against `ROLES`.
