# Data flow and file contracts

All repo data lives in `codeautopsy/data/repos/<owner>__<repo>/` (git-ignored).

## `manifest.json` → `snapshot` (Phase 3)
`{schema_version, status, url, owner, name, requested_ref, default_branch, commit_sha, tree_sha, tree_truncated, files_verified, ingested_at, reason}`. `status` is `pinned`, `unpinned` or (for manifests without the object) `legacy_unpinned`. Read it with `ingestion.snapshot.snapshot_of_manifest`. `files` and `skipped_files` are sorted by path.

## `parsed/repo_blueprint.json` (Phase 3)
Layout and rules in [REPO_BLUEPRINT.md](REPO_BLUEPRINT.md). Read it with `blueprint.load_blueprint`, which rejects outdated files. `parse_manifest.json` carries the outcome as `blueprint_summary` (`status`: `complete`, `partial` or `failed`).

## `GET /api/architecture/{repo_key}` (Phase 4)
A view model computed from `repo_blueprint.json`; nothing is stored. Contract: `architecture/models.py`, mirrored in `codeautopsy-web/src/architecture/types.ts`. See [ARCHITECTURE_VIEWS.md](ARCHITECTURE_VIEWS.md).

## `parsed/call_graph.json`
```json
{ "repo_owner": "...", "repo_name": "...",
  "nodes": ["Signer.sign", "..."],
  "adjacency": {"A.run": ["A.step"]}, "reverse_adjacency": {"A.step": ["A.run"]},
  "edges": [{"caller_file": "a.py", "caller_function": "run", "caller_qualified": "A.run",
             "callee_name": "step", "callee_resolved": "A.step", "call_line": 3, "is_resolved": true}] }
```
From schema 2, `call_line` is the real line of the call expression (`line_exact: true`); for languages whose parser only knows the function start (everything but Python) `line_exact` is false and `call_line` is the function's start line. `parse_manifest.json` also records `schema_version`.

## `parsed/repository_evidence.json` (Phase 2)
Findings and relationships; layout in [EVIDENCE.md](EVIDENCE.md). `parse_manifest.json` carries its counts as `evidence_summary`. A cached parse without current evidence is re-parsed. Deterministic except for the `run` object.

## `parsed/entry_points.json` (Phase 1B)
List of `{file_path, confidence, confidence_score, signals, entry_functions, entry_type, mechanism, symbol, evidence:[{kind,line,detail,weight}], explanation}`; legacy keys unchanged. `parse_manifest.entry_points` lists the `high` files.

## `parsed/parse_manifest.json` → `resolution_metrics` (Phase 1A, extended in 1B)
| Field | Meaning |
|---|---|
| `total_calls_extracted` | sum of `len(ParsedFunction.calls)` |
| `builtin_calls_skipped` | calls the builder ignores (print, len, console, …) |
| `call_edges_considered` | `extracted − skipped` = number of CallEdge records |
| `resolved` / `unresolved` | by `is_resolved` |
| `resolution_rate` | `resolved / considered`; `null` when there are no calls |
| `unresolved_by_reason` | `ambiguous_name`, `no_definition_in_repo`, `external_import`, `unique_definition_not_linked`, `unknown` |
| `by_language` | per-language `{calls, resolved, unresolved}` |
| `status_counts` (1B) | `{resolved, ambiguous, unresolved}`; legacy `unresolved` = ambiguous + unresolved |
| `resolved_by_basis`, `resolved_by_evidence` (1B) | established vs inferred, and which rule fired |
| `by_module` (1B) | per caller directory: `{calls, resolved}` |
| `distinct_resolved_pairs` (1B) | unit-free count of resolved caller→callee pairs |
| `consistent` / `problems` | result of `validate_resolution_metrics` (identities); inconsistencies are also added to the manifest `errors` |

Manifests written before Phase 1A have no `resolution_metrics` (treated as `{}` = not measured).

## `eval/golden.jsonl`
One JSON object per line; `#` lines are comments. Fields: `id, question, repo_owner, repo_name, reference_answer, golden_functions, golden_chunk_ids, golden_chunk_refs, golden_notes`. `golden_chunk_ids` are UUIDs regenerated on every chunking run (a snapshot); `golden_chunk_refs` are the stable identities and the source of truth — the evaluator resolves them to current IDs at run time (`resolve_golden_chunk_ids`); `find_golden_problems` cross-checks refs, functions and (optionally) the ID snapshot against `chunks/chunks.jsonl`.
