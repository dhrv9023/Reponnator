# Product simplification audit

Written 2026-12-24. Part 1 describes the app before the change, Part 2 the target, Part 3 what was done.
The public homepage (`?view=hero`) was out of scope and is unchanged.

## 1. Before

### Routes

There is no router library. `App.tsx` reads `?view=` and `?repo=`; `components/product/nav.ts` changes them.

| `?view=` | Screen | API used before |
| --- | --- | --- |
| `hero` | Public homepage | `GET /api/repos` |
| `repos` | Repositories | `GET /api/repos`, `/api/jobs` |
| `ingestion` | Analysis progress | `POST /api/repos/ingest`, `/parse`, `/chunk`, `/story`, `GET /api/jobs/{id}` |
| `overview` | Readiness table, four lists, languages, limits | seven requests: repository, four architecture views, architecture overview, story |
| `architecture` | Four tabs, one of them a graph explorer | `/api/architecture/{key}` and six sub-paths |
| `story` | Repponator report | `GET /api/story/{key}` |
| `workspace` | Questions and answers | `POST /api/qa` |
| `academy` | Engineering Academy | none, static |

### Features

| Existing area/feature | Current behavior | User value | Decision | Reason | Dependencies/risk |
| --- | --- | --- | --- | --- | --- |
| Homepage | Submit a repository, list recent ones | High | Keep, untouched | Approved | Its menu links to every other route, so all routes must keep working |
| Overview | Says what is *ready*, then lists parts, entry points, services and deployment | Medium | Simplify (rewritten) | Answered "what did the tool do?", not "what is this project?" | `tests/test_product_journey.py`, browser scripts |
| Q&A | One question box, sources listed under the answer | High | Keep, make primary | This is the product | `rag/`, `api/routers/qa.py` |
| Source inspection | Snippets inside each citation, or a file view inside Architecture | High | Consolidate into one panel | A snippet has no surroundings, and Architecture was a detour | New endpoint, must stay inside the repository folder |
| Architecture overview, key files | A second, longer overview | Medium | Hide behind "Structure and dependency map" | Repeated the Overview | The brief reuses its rules |
| Dependency explorer, application flow | Graphs | Low for most, real for some | Hide (same place) | Dense, needs explanation | Report claims link into it |
| Repponator report | Long evidence-backed narrative; the slowest stage of every analysis | Low at first contact | Hide behind "Detailed report", written on request | Repeated the Overview and delayed the first question | `story/`, its tests, claim links |
| Academy | Explains CodeAutopsy itself | Learning, not repository work | Secondary | Not part of understanding a repository | Homepage menu still links to it |
| Analysis page | Four stages, honest states | High | Simplify | The report stage is no longer needed here | `useJobPoller`, 409 re-attach |
| Command palette | Go to a page or repository | Medium | Keep, reordered | Also the repository switcher | None |
| Help chat | Guided help | Low | Keep | Also on the homepage | Its scripted text is homepage content, so it was not edited |
| `components/Workspace.tsx`, `Diagram/*`, `ui/*`, `/api/diagram` | Not reachable | None | Leave | Unused by the app; `/api/diagram` still has tests | Can be deleted in a separate change |

### Journeys before

1. Submit, wait for four stages including a model-written report, land on a readiness table.
2. To learn what the project does: Overview, then Architecture, then Repponator. Three partial answers.
3. To check an answer: expand a snippet, or leave for GitHub.

### Friction and inconsistencies

- Four equal menu entries, three of them describing the same repository.
- Internal names on screen: Repponator, Architecture views, "medium confidence".
- The same suggested questions for every repository, whether or not they applied.
- A refusal was followed by "closest matches", which looked like support.
- Reloading the page lost the conversation.
- Follow-up questions did not work. See [Retrieval and answers](#retrieval-and-answers).

### Protected

Homepage; retrieval settings (reranking and MMR stay off); benchmark labels, held-out questions, review records and frozen datasets; stored repositories, indexes and jobs; the root README; the rule that a local model never falls back to a cloud provider.

## 2. Target

```
Homepage ─ Repositories ─ Analysis
                 │
          Repository
          ├─ Overview              what it is, stack, where to start, how it works
          │   ├─ Structure and dependency map     (secondary)
          │   └─ Detailed report                  (secondary, on request)
          └─ Ask your Codebase     conversation
        Source panel: opens over either, never a place of its own
```

- **Understand:** submit, wait for the index, read the Overview, open two or three files beside it.
- **Ask:** ask, read, click a source, see the exact lines next to the answer, ask a follow-up.
- **Go deeper:** the two links at the end of the Overview. Each has a way back.

## 3. Done

### Consolidated, hidden, retained, retired

| | What |
| --- | --- |
| Consolidated | Readiness table, major parts, entry points, services, deployment and languages into five sections. Snippets, file excerpts and evidence links of the two main screens into the source panel. |
| Hidden | Architecture and the report left the header and are linked from the Overview and the command palette. The Academy is in the palette, the small-screen menu and the repositories page. All addresses still work. |
| Retained | Every backend module, API and test of the hidden features. |
| Retired | The report as a stage of every analysis; generic suggested questions; the confidence label; "closest matches" under a refusal. No backend feature was deleted. |

### Overview

`architecture/brief.py` selects everything from the existing analysis. No model is called. Each fact says how it is known: *declared* in a manifest, *imported*, *set up in code*, *used in code*, or *judging by its name*. A section without evidence says so. An example path is shown only when every call in it was established.

### Retrieval and answers

The index, chunking, embeddings, BM25, fusion and ranking are **unchanged**. These defects were reproduced first, then fixed:

| Defect | Reproduction | Fix |
| --- | --- | --- |
| Follow-ups never saw earlier turns | The pipeline read `context._history_text`, which nothing sets | The compressor's history is passed to the prompt |
| Long conversations failed | `_compress_history` raised from the third stored turn (3 to 6 turns tested) | Slice a list, not a dict |
| An answer could come from another conversation | The cache key was the question text alone | Only a first question uses the cache |
| A cached answer started no conversation | The turn was not recorded | It is recorded |
| Cached answers outlived a new index | The key had no index version | The index time is part of the key |
| Refusals carried sources | "What is this project for?" was refused, yet shown as an answer with 5 unrelated sources | Refusals have none; partial answers keep only the code they name |
| "What does this project do?" could not be answered | READMEs are not in the index of any of the four test repositories checked | The README and GitHub description are quoted, with a citation and no model |
| The faithfulness check deleted correct sentences | It compared each sentence with the first 2,000 characters of the context only, and read the model's "neutral" score as "supported". See the measurement below | Each sentence is compared with the six closest chunks, and only "supported" counts |

**Faithfulness check, measured.** 39 sentences from 8 recorded answers were checked against the code retrieved for their own question, then against the code retrieved for a different question. A good check keeps the first and rejects the second.

| Rule | Keeps, own code | Keeps, unrelated code |
| --- | --- | --- |
| Before | 23 of 39 | 19 of 39 |
| After | 27 of 39 | 7 of 39 |

The threshold (0.55) is unchanged. The number of chunks (six) was chosen on these same 39 sentences, so this is a small check and not a benchmark. It takes about 1 to 4 seconds for most answers and 12 for the longest one here.

Regression tests: `tests/test_qa_conversation.py`, `test_qa_integrity.py`, `test_source_window.py`, `test_brief.py`.

### Known limits

- Answers from a 3B local model contain mistakes even when the cited lines are right. A citation shows where to check, not that the answer is correct.
- ~~Unmatched sentences are removed~~: changed on 2026-12-25. Sentences stay, with a note on what is not in the code found. See `QA_RELIABILITY_EVALUATION.md`.
- The source panel masks text that looks like a secret. It sometimes masks harmless code, such as a type after `secret_key:`.
- ~~"Stop" only stops waiting~~: changed on 2026-12-25. It now also stops the local model.
- The help chat still uses older names; its text also appears on the homepage.

### Proposed README text

The root README is protected and was not edited. Suggested replacement for its feature list:

> - **Overview:** what a repository does, its technology stack, which files to read first and how it works, each with its source.
> - **Ask your Codebase:** answers from the code itself. Every source opens at the exact lines of the analysed commit.
