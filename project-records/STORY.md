# Evidence-backed Repponator story (Phase 5)

The story page explains an analysed repository in seven sections. Every sentence on it is a **claim**, every claim cites
**facts**, every fact cites **references** that point at code, documentation or analysis totals. The model writes claims
from facts; it never writes a free narrative that gets citations attached afterwards.

Code: `codeautopsy/story/` (`schema.py`, `facts.py`, `tech.py`, `generate.py`, `llm.py`, `validate.py`, `verify.py`,
`pipeline.py`), API `codeautopsy/api/routers/story.py`, UI `codeautopsy-web/src/components/Story/`.
Tests: `tests/test_phase5_story.py`, `tests/test_phase5_links.py`, fixtures `tests/story_fixtures.py`.
Evaluation: `eval/story_eval.py`, results in `eval/results/`.

The Phase 7 narrative (`story/repponator.py`, `story_output.json`: origin story, founding metaphor, design rationale written
as the authors' intention) is no longer used by the API or the UI. Its module stays for two legacy test files; an old
`story_output.json` is reported as `legacy` and never shown.

## Pipeline

```
RepoBlueprint (validated, pinned)  +  ingested README / manifests
   │
   ▼  story/facts.py          deterministic: numbered facts F01…, each with references
fact sheet ── Layer A sheet check (validate.check_sheet)
   │
   ▼  story/generate.py       model call 1: claims per section, citing fact ids only
raw claims ── Layer A per claim (validate.ClaimChecker)   → rejected (reasons kept)
   │
   ▼  story/verify.py         model call 2: does each claim's facts support it?  → unsupported / partly supported: removed
claims ── assembly (pipeline._Assembler): required content, evidence strength, limitations, view links
   │
   ▼
story/evidence_story.json  (+ story/history/<time>_<key>.json, last 10)
```

## Schema (`story/schema.py`, `STORY_SCHEMA_VERSION = 2`)

| Object | Fields that matter |
|---|---|
| `Reference` | `id` (`ev_`/`be_` blueprint evidence, `doc_` documentation lines, `an_` analysis total), `kind`, `file`, `start_line`, `end_line`, `quote` + `quote_sha` (doc), `rule`, `provenance`, `confidence` (evidence), `source_url` (GitHub at the analysed commit; `None` when not pinned) |
| `Fact` | `id` (`F01`), `kind` = `documented` / `observed` / `discrepancy` / `gap`, `basis` (`inferred` when it rests on an inferred link), `topic`, `sections`, `text`, `terms` (names a claim may use), `references`, `entities`, `views` |
| `Claim` | `claim_id`, `section_id`, `text`, `claim_type` = `documented` / `observed` / `inferred` / `not_established`, `origin` = `model` / `fact`, `fact_ids`, `evidence_ids`, `blueprint_refs`, `views`, `strength`, `check` (`layer_a`, `layer_b`, reason, notes), `limitations` |
| `Story` | `status` = `complete` / `partial` / `unverified` / `facts_only`, `status_detail`, `commit_sha`, `pinned`, `blueprint_hash`, `fact_sheet_digest`, `generation` (mode, provider, model, prompt and facts versions, calls with seconds/tokens/outcome, verification, error, cache key), `sections`, `facts`, `references`, `rejected`, `counts` |
| `StoryEnvelope` (GET) | `available`, `is_current`, `stale_reasons`, `legacy`, `story`, current blueprint hash and commit, `history` |

UI labels: Documented / Observed in source / Inferred / Not established. **Evidence strength** (`strong`, `moderate`,
`limited`, `none`) comes from the confidence of the cited evidence (analysis totals and exact documentation quotes count as
strong for what they state), capped at `moderate` for inferred links and at `limited` for inferred claims. It describes how
direct the evidence is, not the probability that the claim is true.

## Facts (`story/facts.py`)

Built by code from the blueprint, never by a model; the same blueprint gives the same facts, ids and digest.

| Section | Facts |
|---|---|
| Mission | README title and first prose paragraphs (exact line ranges, redacted), manifest `description`, package docstrings |
| Blueprint | languages, top-level components with type and traits, frameworks with usage level, frontend requests matched to backend routes (`calls_api`, inferred) |
| Journey | entry points by type; for every verified HTTP route: reaches a system through established calls only, only through an inferred call, or not at all; where tracing stops (unresolved calls and reasons); up to three example routes; queues |
| Characters | data store clients (engine, operations; declared-only clients are said to be declared), outside HTTP services, messaging clients, largest directories |
| Choices | configured infrastructure (configured, not running), dependency usage levels, README technologies the code shows, **discrepancies** |
| Weak points | call resolution totals, blueprint unknowns, partial analysis, unpinned snapshot, candidate entry points, skipped files, static-analysis limitation |
| Verdict | entity totals and blueprint status |

**Discrepancies** (`story/tech.py`): a short hand-written list of technologies (data stores, brokers, infrastructure,
frameworks, protocols, model providers). A technology the README names but the blueprint does not show at all, or shows
only as a declared dependency, becomes a `discrepancy` fact that names both sides: what the README line says and what the
code uses. "Not found" covers ingested files only.

## Layer A (`story/validate.py`) — deterministic

Sheet: built from the current blueprint (hash); evidence ids exist with the same file and lines; files ingested and lines
in range; documentation lines unchanged (sha256); every fact keeps a valid reference.

Links: fact entity ids must exist in the blueprint; a view link must name a node or edge the built view draws, otherwise it is
dropped. A request-link fact opens the `calls_api` relationship itself (`?view=architecture&edge=…`).

Claim (each failure is a rejection reason): known section and type; one paragraph of 12–600 characters; 1–8 cited facts,
all known (**unknown fact id → rejected**); documented claims cite documentation and say so; observed claims cite no
documentation; inferred claims are worded as inferences; not-established claims cite a gap or discrepancy; claims resting
only on inferred links say "inferred"; no intention or design-rationale language unless documentation says it; every
technology name and distinctive identifier is in a cited fact; every number is in a cited fact; no story-telling or
marketing words; at least one shared content word or number; no duplicates.

Layer A decides structure, not truth: a claim with overlapping words and numbers can still misread its facts.

## Layer B (`story/verify.py`) — model judgement

One call per story (batches of 30) with each claim and the text of its cited facts. Verdicts: supported (kept),
partially supported (**removed**), unsupported (**removed**), uncertain (an inferred claim is kept as limited; any other
claim is rewritten as "Possibly: …", typed inferred, checked again by Layer A). A missing verdict counts as uncertain.
The verifier is a model reading the same facts: a filter, not a proof. Its behaviour is measured below, not assumed.

## Required content (assembly)

The journey section always cites route coverage and where tracing stops (or that there are no routes); every discrepancy
appears in choices or weak points; weak points has at least two claims; no section is empty. Missing content is added as
the fact itself (`origin = fact`) and the story becomes `partial`.

A test stand-in (`get_model_info()["is_fixture"]`) marks the story `generation.fixture`, and the page says it was not written by a
language model.

## Failure handling

| Situation | Result |
|---|---|
| No blueprint / outdated blueprint | nothing generated; API job failed ("run the parse step again") |
| Provider missing, error, or a call longer than `CALL_TIMEOUT_S` (150 s, wall clock, `story/llm.py`) | **facts-only** story: facts stated directly, `status = facts_only`, error recorded; the API job is marked **failed** |
| Answer is not the expected JSON | retried once with the error appended (`MAX_ATTEMPTS = 2`); then facts-only |
| Verifier fails | claims that passed Layer A kept with `layer_b = not_run`; `status = unverified` |
| Required content missing or rejected | filled from facts; `status = partial` |

A provider error is not retried by the story layer (LLMClient already retries); a timed-out call is abandoned. Token counts
come from `LLMClient.last_usage` when the provider reports them.

## Versions, cache, staleness

Recorded on every story: commit, blueprint hash, fact-sheet digest, `STORY_SCHEMA_VERSION`, `FACTS_VERSION`,
`PROMPT_VERSION`, provider and model. Cache key = sha256(fact-sheet digest | prompt version | facts version | schema |
provider:model); the same key reuses the stored story unless `force`. GET compares the stored story with the current
blueprint and generator versions; a mismatch returns `is_current: false` with the reasons and the page shows a banner.
History keeps the last 10 generations.

## Request-flow investigation (Part 3)

Two gaps from Phase 4 were traced to their cause and closed only where the target is established:

* **Module-level shared objects.** `api/services/__init__.py` re-exports `job_manager` (an instance); the resolver read
  `from api.services import job_manager` as the submodule. Now (`parsing/symbol_resolver.py`): a package re-export that
  resolves wins over a same-named submodule, and a module-level name is typed only when every module-level binding is the
  same constructor of a repository class and no function rebinds it (`ParsedFile.module_bindings`, parser schema 3).
  These calls are **inferred** (`module_instance`). On this repository: routes reaching a system 1/21 → 8/21; inferred calls
  354 → 386 (all 32 new edges `job_manager.X → JobManager.X`, reviewed); chromadb, langchain_community, itsdangerous
  unchanged. The other 13 routes read or write JSON files, which the evidence layer does not model.
* **Frontend → backend.** `architecture/api_links.py`: a request inside the system (relative URL, localhost, private
  address) is linked to a route only if the method matches and every path segment matches exactly one verified route
  (a computed segment matches only a route parameter). Relationship `calls_api`, always **inferred** (the code names an
  address, not the process that answers). Several fitting routes → listed as ambiguous; none → listed as unmatched. On
  this repository: 12 requests in `codeautopsy-web` → 12 routes in `codeautopsy`, 0 ambiguous, 0 unmatched.

## Evaluation (`eval/story_eval.py`)

Seven labelled fixtures (`tests/story_fixtures.py`): simple library, web app, monorepo, external HTTP, queue-based,
database, misleading README (README: PostgreSQL, Redis, Kubernetes; code: SQLite only). Labels were written from the fixture text
before the pipeline ran.

Run `python -m eval.story_eval` (from `codeautopsy/`, offline). Results 2026-12-20, in `eval/results/story_eval_scripted.json`:

| Measure | Result | Kind of check |
|---|---|---|
| Fact labels (discrepancies, stores, services, route reach, API links) | 7 / 7 fixtures | deterministic |
| Expected components present, none invented | 7 / 7 | deterministic |
| Adversarial and valid claims through Layer A | 63 / 63 as expected | deterministic |
| Sections non-empty, references valid | 7 / 7 | deterministic, stand-in model |
| Provider error, invalid JSON, timeout | facts-only page, no model claims, error recorded | deterministic |
| Misleading README: PostgreSQL, Redis, Kubernetes stated as used | all 3 rejected | deterministic |
| Misleading README: invented behaviour about a real client ("encrypts every entry") | **kept** with an accept-all verifier | needs the semantic check |

An example story is in `eval/results/story_fixture_example.md`. The fixtures and labels were written by the authors of the
pipeline, so these numbers are regression checks, not accuracy on real repositories.

`story_eval_live.json` and `story_review_live.md` record an earlier live run (2026-12-18, Gemini 2.5 Flash, fact rules
version 1, reviewed by an AI assistant, not a person). It was not repeated, and **real provider output is not validated for
the current code**.

## Limitations

* Static analysis only; nothing was executed. "Not found" means not found in the ingested files.
* The technology list is short and hand-written; unlisted technologies are neither checked nor reported as discrepancies.
* Layer B shares the facts with the generator and can share its mistakes; the labelled verifier set is small.
* Facts are templates; a template's wording can mislead (the first review found one, since fixed).
* The README is untrusted input. It reaches the model only as quoted fact text, and claims are checked against facts, but a
  README can still steer which facts a claim emphasises.
* No claim of universal accuracy: the numbers above are for these fixtures and this repository.
