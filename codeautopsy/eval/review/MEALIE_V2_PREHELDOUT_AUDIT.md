# Mealie v2 pre-held-out audit

**Status:** audit only. All 49 labels are pending human review. The held-out set is not frozen and has not been run.
No dataset, retrieval, indexing or evaluation code was changed. Written by the assistant that wrote the labels and
the evaluator, so this is not an independent review.

**Re-checked 2026-12-21** (same assistant model, so still not independent). Reproduced from the files: source lines
and presence, the matching table, both overlap and ceiling tables, ChromaDB parity, the Step 1 effects and the
dummy serialisation. Not re-run: the literal-name searches for m29 and m45, and the extra-field (`.env`) loading.

## Decisions needed
1. **Evaluator:** stop counting summary chunks as exact evidence (section 2). This affects 4 references: m05, m08, m26, m43.
2. **Index:** whether to index class fields and module-level code. Six of the seven missing lines need it (section 1).
3. **Labels:** what to do with m38, where only 1 of 5 references can be retrieved, and m43, where 0 of 1 can (section 4).

Decide all three before freezing. Any index change must be measured on development questions only.

## Scope
| | |
|---|---|
| Repository | mealie-recipes/mealie v3.33.0, commit `43922816a2b8a06c232a7c290e3f9bf58caa831b`, checkout clean |
| Dataset | `mealie-3.33.0-v2`, SHA-256 `105c7ffea7ce56157c637aacd021f359b3ae5ef89678efdc48410d3192c8f866` |
| Index | 8,725 chunks; ChromaDB and `chunks.jsonl` hold the same ids and the same text |
| References | 96: 46 development (23 questions), 50 held-out (22 questions) |

**How reachability was tested.** Development questions m29, m43 and m45 were run through semantic search (top 15),
BM25 (top 10) and the application default (top 10), as written and as a literal identifier. For held-out m36 and
m38 **nothing was searched**: presence was checked by reading chunk text, so their retrieval reachability is untested.

**Definitions.** *Present* means the cited source line appears in some chunk's text. *Supporting* means another
chunk shows related code but not that line.

## 1. The seven `not_indexed` references
None of the seven cited lines is in the corpus verbatim. Class fields and module-level assignments are not chunked:
the `AppSettings` class summary even reads "Attributes: none". One correction to the v2 label: **a fragment of the
`MaskedNoneString` line is indexed**, as a lambda chunk, so "not in any chunk" is too strong for it.

| Question | Reference | Source line | Chunk with the line | Source presence | Retrieval reachability | Explanation |
|---|---|---|---|---|---|---|
| m29 (dev) | `SQLITE_MIGRATE_JOURNAL_WAL` | settings.py:310 | none | **Absent.** The name occurs in 2 chunks | Line: impossible. Supporting `21d1436a-05ed-461d-9d8b-5c3f297592b2`: rank 1 for the question and for the literal name | The support shows the flag being read, not its declaration or default |
| m36 (held-out) | `DB_ENGINE` | settings.py:307 | none | **Absent.** The name occurs in 15 chunks | Line: impossible. Support not tested | `30e5a566-db90-4493-9f30-9569b820760d` and `5d5698a1-339e-43fb-8063-fd992b2b5887` show `app_settings.DB_ENGINE or "sqlite"`; they are already credited as reference 3 |
| m38 (held-out) | `REVERSE_PROXY_AUTH_SECRET` | settings.py:504 | none | **Absent.** The name occurs in 5 chunks | Line: impossible. Support not tested | `8973a081-6384-4e70-aee7-e772e42c0fa7` and `0ef4e9d1-b98f-4a1a-994e-5f60545ec9a1` show it used as a shared secret. They do not show that it is a plain, unmasked string, which is the point of the label |
| m38 (held-out) | `SCRAPER_PROXY_URL` | settings.py:536 | none | **Absent.** The name occurs in 6 chunks | Line: impossible. Support not tested | `resilient_fetch` (e.g. `b6f07a12-e8e3-441f-a36f-85a01f6f0a24`) shows its use, not its type |
| m38 (held-out) | `MaskedNoneString` | settings.py:65 | `925205c3-8c67-4026-8150-f26865d3ffb4` holds a fragment | **Partly present.** The chunk is named `lambda_line_65` and contains `lambda x: None if x is None else "*****"`. The names `MaskedNoneString` and `PlainSerializer(` are missing | **Inaccessible through the symbol.** The chunk is in both indexes; not tested | The evaluator looks for symbol `MaskedNoneString`, so it would not credit this chunk |
| m38 (held-out) | `SMTP_PASSWORD` | settings.py:342 | none | **Absent.** The name occurs in 5 chunks | Line: impossible. Support not tested | `187a0fcf-9e9f-49bc-bf7c-cc9d499304a3` (`test_sensitive_settings_mask`) asserts that this field and three others dump as `*****`: strong support |
| m45 (dev) | `__registrar` | ingredient_parser.py:317 | none | **Absent.** The name occurs in 1 chunk | Line: impossible. Supporting `9a17b47f-5e5d-48cc-bdb9-1bc9ebb7e82c`: semantic rank 9 for the question, outside the default top 10; default rank 2 for the literal name | `get_parser` shows the lookup and the NLP default, not the mapping. It is already credited as reference 1 |

By your four categories:
- **Absent from the corpus:** six (all but `MaskedNoneString`).
- **Present but inaccessible through symbol metadata:** `MaskedNoneString`, in part.
- **Present but not retrieved by the tested query:** none of the seven. (m45's *other* reference, `get_parser`, is:
  the default top 10 misses it.)
- **Represented through a supporting chunk:** all seven to some degree. It is adequate for `SMTP_PASSWORD` and
  `DB_ENGINE`, and insufficient for the two plaintext settings in m38.

"Impossible" applies to this index only. A chunker that emits class fields and module-level code would change it.

## 2. Evidence-to-chunk matching (m26, m43)
`matches()` in `eval/retrieval_benchmark.py` decides as follows:
- **Reference with a symbol:** same file and same symbol name.
- **Reference without a symbol:** *any* file summary, import context or module context chunk of that file.
- **Anchor text:** checked only for parts of a split function. Other chunks are credited without it.

| Question | Reference | Credited chunk | Exact line overlap | Summary support | What the credit rests on |
|---|---|---|---|---|---|
| m26 ref 1 (held-out) | routes/\_\_init\_\_.py:23 | `de9756e4-7a1e-4679-a2e5-dd8cf7c3da84` file summary | No | **Partial:** lists the imported route modules, not the `include_router` calls | File name and chunk type |
| m26 ref 2 (held-out) | app.py:157 `api_routers` | `d58fb563-0a74-4fba-9497-9b8d5122e793` function | **Yes** | n/a | Exact |
| m43 ref 1 (dev) | app.py:115 | `4f9e8425-2232-41d3-a6f1-45d963d1aca2` file summary | No | **Weak:** imports the middlewares; import order is not registration order | File name and chunk type |
| m43 ref 1 (dev) | app.py:115 | `960cd1ee-da9d-45d5-899f-e8dae818b181` import context | No | **Weak:** same | File name and chunk type |

For m43 no chunk contains the registrations. The only chunk in the corpus with an `add_middleware(` call is a test
(`9c622c86-5e66-4a4f-a824-81c427e7f691`). A hit on m43 therefore cannot show that the answer was found.

**The same problem affects two more references.** Checking all 96:

| Match | Dev | Held-out |
|---|---|---|
| Exact line in the credited chunk | 42 | 43 |
| Credited on metadata only | 2 (m05 ref 1, m43 ref 1) | 2 (m08 ref 2, m26 ref 1) |
| No chunk credited | 2 | 5 |

m05 (`8b2ea304-e4f3-4eb6-b3dc-c63a6935d2ea`) and m08 (`f28ce6c4-648f-40a0-ac7a-cbc685513155`) are class summaries. m05's carries the class docstring and is good support;
m08's lists the method names. Neither is the cited line.

**Effect on the Step 1 development results** (v1 labels):
- m05's Recall@5 of 0.5 and MRR of 1.0 in the default configuration come only from the class summary. Without that
  credit, default Recall@5 falls from .467 to .446, the same as semantic-only. RRF without name lookup stays at .467.
  Default MRR@10 falls from .462 to .418, below RRF without name lookup (.432), and Recall@10 from .576 to .554.
- The old and new tokenizer are affected equally in the default configuration, so that difference stands.
- m43 gave BM25 and the reranked configurations Recall@10 of 1.0 on this question, and adds one to the reported
  BM25 coverage (18 of 44 becomes 17).

**Smallest proposed correction (not implemented)**
1. In `resolve()`, label each credited chunk `exact` if it contains the reference's anchor, otherwise `supporting`.
   On today's data this moves exactly the four references above.
2. Compute the main metrics from `exact` only, and report a second "including supporting summaries" figure.
3. Have `dataset_audit` list `supporting` matches. It already prints a note for them.

Supporting summaries stay visible; they just stop counting as source evidence. The change alters the evaluation
code hash, so it must land before the freeze.

## 3. Overlap between development and held-out
Four separate measures, over 22 answerable held-out questions. They must not be added together.

| Measure | Shared items | Held-out questions |
|---|---|---|
| Identical chunk id | 5 | **4:** m04, m08, m14, m20 |
| Identical canonical reference (file, symbol and line) | 2 | **2:** m04, m08 |
| Identical symbol (full name) | 4 | **4:** m04, m08, m14, m20 |
| Same source file | 14 | **15:** m04 m08 m10 m12 m14 m18 m20 m24 m26 m28 m30 m34 m36 m38 m44 |

**Chunks**

| Chunk | Symbol | Dev | Held-out |
|---|---|---|---|
| `50e76023-76f6-4634-b00e-657f82f0106a` | `ShoppingListService.can_merge` | m17 | m04 |
| `adabf51a-584c-4ed4-8920-1c53c04249ff` | `RecipeBulkScraperService.scrape` | m23 | m08 |
| `68f89cd2-8e87-48ed-9579-ca8d778a4535` | `CredentialsProvider.authenticate`, second part | m13 | m14 |
| `c122b45a-8e64-4ca2-b52a-2d65186ecb83` | `CredentialsProvider.authenticate`, first part | m19 | m14 |
| `41e90d06-c025-47ca-8be9-5a744b6054f7` | `SchedulerService.start` | m15 | m20 |

**Canonical references:** `shopping_lists.py:56 can_merge` (m17 / m04) and `recipe_bulk_scraper.py:83 scrape` (m23 / m08).
m14 and m20 share a symbol and chunk with development questions but cite different lines.

**Symbols:** the four named in the chunk table. Matching on the last part of the name alone would add `__init__`
(m30, m44), which belongs to unrelated classes and is a false match.

**Files**

| File (under `mealie/`) | Dev | Held-out |
|---|---|---|
| app.py | m43 | m10 m18 m20 m26 m38 |
| core/security/providers/credentials_provider.py | m01 m13 m19 | m14 |
| core/settings/db_providers.py | m09 | m36 |
| core/settings/settings.py | m29 m35 m37 | m12 m36 m38 |
| db/db_setup.py | m29 | m28 |
| repos/repository_generic.py | m27 | m30 |
| routes/auth/auth.py | m11 m19 m25 | m24 |
| services/event_bus_service/event_bus_listeners.py | m21 | m44 |
| services/event_bus_service/event_bus_service.py | m21 | m44 |
| services/household_services/shopping_lists.py | m17 | m04 |
| services/openai/openai.py | m33 | m34 |
| services/scheduler/scheduler_service.py | m15 m41 | m20 |
| services/scraper/recipe_bulk_scraper.py | m23 | m08 |
| services/user_services/user_service.py | m13 | m10 |

A shared file does not show a shared chunk. No question was removed or rewritten.

## 4. Recall ceilings
- **A, end-to-end:** references whose line is present, divided by all references.
- **B, reachable evidence:** the same numerator, divided by references whose line is present. At best it is always
  1.0, or undefined when nothing is present. It is useful only for scoring actual results.
- **As scored today:** what the current matching logic could credit.

No question has more than five references, so the top-5 cut-off adds no further limit.

| Question | References | Present | A | B | As scored today |
|---|---|---|---|---|---|
| m29 (dev) | 2 | 1 | 1/2 = 0.500 | 1/1 | 1/2 = 0.500 |
| m36 (held-out) | 3 | 2 | 2/3 = 0.667 | 2/2 | 2/3 = 0.667 |
| m38 (held-out) | 5 | 1 | 1/5 = 0.200 | 1/1 | 1/5 = 0.200 |
| m45 (dev) | 2 | 1 | 1/2 = 0.500 | 1/1 | 1/2 = 0.500 |
| m26 (held-out) | 2 | 1 | 1/2 = 0.500 | 1/1 | 2/2 = 1.000 |
| m43 (dev) | 1 | 0 | 0/1 = 0.000 | 0/0, undefined | 1/1 = 1.000 |
| m05 (dev) | 2 | 1 | 1/2 = 0.500 | 1/1 | 2/2 = 1.000 |
| m08 (held-out) | 2 | 1 | 1/2 = 0.500 | 1/1 | 2/2 = 1.000 |

**m38:** 0.2 holds for exact source lines: five references, and only `lifespan_fn` (`20a13af3-db03-4efd-882e-55b2bfaa0ef9`) is present. Counting
the `lambda_line_65` fragment would make it 2/5 = 0.4. Either way, neither plaintext setting can be retrieved, and
they carry the answer.

| Split | Questions | References present | Mean ceiling A | Mean ceiling as scored today |
|---|---|---|---|---|
| Development | 23 | 42 of 46 | 0.891 | 0.957 |
| Held-out | 22 | 43 of 50 | 0.903 | 0.948 |

**How to present it in the final report**
- Lead with end-to-end recall (A) beside its ceiling, for example "Recall@5 0.xx of a possible 0.90".
- Give reachable-evidence recall (B) second, labelled as ranking quality on indexed evidence. State its smaller
  denominator and exclude 0/0 questions by name.
- Never report B alone: it hides the indexing gap.
- The ceilings depend on the index, so recompute them after any chunking change.

## 5. m38: settings in the startup log
**What the pinned source does**
- `app.py:75-84` logs `settings.model_dump_json(...)` at INFO on every startup, excluding `SECRET`,
  `SESSION_SECRET`, `DB_URL` and `DB_PROVIDER`.
- `MaskedNoneString` (`settings.py:63-66`) is a string type that serialises as `*****`, or null when unset.
- The production log configuration sends this to standard output and to `${DATA_DIR}/mealie.log`, a rotating file
  (10 MB, 3 backups). `LOG_LEVEL` defaults to `info`.

| Setting | Type | In the startup dump |
|---|---|---|
| `SECRET`, `SESSION_SECRET` | `str` | Excluded |
| `SMTP_USER`, `SMTP_PASSWORD`, `LDAP_QUERY_PASSWORD`, `OIDC_CLIENT_SECRET` | `MaskedNoneString` | `*****` |
| `REVERSE_PROXY_AUTH_SECRET` (line 504) | `str \| None` | **The value, if set** |
| `SCRAPER_PROXY_URL` (line 536) | `str \| None` | **The value, if set**; its own documentation shows `http://user:pass@host:port` |
| `SCRAPER_FLARESOLVERR_URL` (line 546) | `str \| None` | The value, if set; sensitive only if it embeds credentials |

Mealie's own test for masked settings covers the four masked fields and neither plaintext one.

**Reproduction.** A hand-written model with the same field types, the same exclusions and dummy values gave:

```json
{"SMTP_PASSWORD":"*****","REVERSE_PROXY_AUTH_SECRET":"DUMMY-shared","SCRAPER_PROXY_URL":"http://dummy:DUMMY-pass@proxy.invalid:8080"}
```

Unset values print as null, so a default installation exposes nothing here.

**Limits of the reproduction**
- It ran none of Mealie's code. It used pydantic 2.9.2; Mealie pins pydantic 2.14.4 and pydantic-settings 2.16.4.
- It shows how the types serialise, not that a running Mealie writes the values to a log.

**Possible wider exposure, unverified.** `AppSettings` allows extra fields (`settings.py:582`), and an extra field is
dumped in plain text in the same reproduction. If pydantic-settings loads unknown keys from Mealie's `.env` file as
extras, values such as `POSTGRES_PASSWORD` in that file would also be logged. pydantic-settings is not installed
here, so this was not tested.

**Evidence needed to confirm exposure**
1. Run the pinned release in a throwaway container with dummy values for both settings and a dummy key in `.env`.
2. Search its standard output and `mealie.log` for the dummy values.
3. Repeat with them unset, and with `LOG_LEVEL=warning`, as controls.
4. Record who can read those logs, which decides the severity.

Call this **"likely from source, not confirmed at run time"**. If confirmed, Mealie's `SECURITY.md` asks for private
vulnerability reporting and no public issue. Nothing was submitted and no one was contacted.

## 6. Recommendations
| # | Recommendation | Why | When |
|---|---|---|---|
| 1 | Separate `exact` from `supporting` matches | Four references are credited without their source line | Before the freeze |
| 2 | Index class fields and module-level statements as their own chunks | Fixes six of the seven missing lines and probably m26 and m43 | Your decision; then rebuild and refresh development results |
| 3 | If the index stays as it is, keep the missing references and report both recalls | Deleting them would hide a real product gap | Human review |
| 4 | Review m38 and m43 with the ceilings in mind | m43 can never be answered from an exact match; m38's key evidence is missing | Human review |
| 5 | Correct the wording for `MaskedNoneString` | It is partly indexed. The v2 flags, `HELDOUT_EVALUATION.md` and the Academy page say otherwise | With the next label edit |

**Unresolved**
- The checkout and index used here are in a temporary session folder
  (`%LOCALAPPDATA%\Temp\claude\s\237253361830\scratchpad\s1`), not the `~/codeautopsy-eval` that
  `docs/HELDOUT_EVALUATION.md` names. A cleanup would delete them. Rebuild into a durable folder before the freeze.
- Is a class summary enough evidence for "What is AsyncSafeTransport?" (m05)? The reviewer should decide.
- Should m38 stay a retrieval question if its key evidence remains unindexed?
- Adding chunks changes what every question competes against. Step 1 numbers, already measured on v1 labels, would
  no longer compare directly.

**Next:** human review of all 49 questions. If an index or evaluator change is approved, refresh the development
benchmark only. Do not freeze or run the held-out set before both are done.
