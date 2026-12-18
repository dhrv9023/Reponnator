# Story claims — review sheet

> **Reviewer: Claude (the AI assistant that built this pipeline), 2026-12-18. This is not an independent human review.**
> Prompt version 5.1. Each claim was compared with the text of its cited facts (the facts are built by code from checked references).
> Result: 28 of 30 correct; 2 with a wrong or overstated detail (#8, #17) that neither check caught.
> Observation: most claims are close paraphrases of one or a few facts; no kept claim in this run is an inference, so this sample
> says nothing about the quality of inferences. Earlier runs (prompt 5.0): 28/30 (two misleading phrases from a fact template, fixed) and 30/30.

Seeded sample (seed 5) of 30 of 130 model-written claims that survived both checks.
Column *review*: `correct` / `wrong` / `overstated` / `unclear`, judged against the facts and the source lines.

## 1. queue — choices — observed (strong, check: supported)

> README.md line 3 names Redis, and the code shows it: broker client Celery.

- **F15** [observed] README.md line 3 names Redis, and the code shows it: broker client Celery.
  - `doc_c216c771f13fb95d` README.md:3-3 — “Celery workers on Redis build reports and write them to PostgreSQL.”
  - `ev_272954a0434dc744` worker/tasks.py:6-9
  - `ev_46e4fced36a7bd71` worker/tasks.py:11-13

review: correct

## 2. monorepo — characters — observed (strong, check: supported)

> Code sends HTTP requests to same origin (relative URL) (an address inside the system) with methods GET, from 1 function.

- **F12** [observed] Code sends HTTP requests to same origin (relative URL) (an address inside the system) with methods GET, from 1 function.
  - `ev_dad5e239b0b36cb2` frontend/src/api/orders.ts:2-2

review: correct

## 3. external_http — verdict — not_established (none, check: supported)

> Static analysis could not establish the database engine for psycopg2, and nothing was executed to prove what runs in production.

- **F10** [observed] The repository root declares the psycopg2 client as a dependency, but no import or call of it was found (database engine not established).
  - `ev_f6576f91ade4e3d2` requirements.txt:3-3
- **F18** [gap] Static analysis only: nothing was executed, so nothing here proves what runs in production.
  - `an_limitations` Analysis limitations

review: correct

## 4. dhrv9023__reponnator — mission — documented (strong, check: supported)

> Documentation specifies that the LLM serves as the final step, supported by a structured knowledge layer built beforehand.

- **F04** [documented] README.md line 35 says: "> This is not a GPT wrapper. The LLM is the last step. The hard part is the structured knowledge layer built before it."
  - `doc_947d6a115f88beb8` README.md:35-35 — “> This is not a GPT wrapper. The LLM is the last step. The hard part is the structured knowledge layer built before it.”

review: correct

## 5. misleading_readme — mission — documented (strong, check: supported)

> The README says that Ledger is a small bookkeeping API that stores entries in PostgreSQL, caches balances in Redis, and is deployed on Kubernetes.

- **F01** [documented] The README (README.md) is titled "Ledger".
  - `doc_193632bf82bbb6e2` README.md:1-1 — “# Ledger”
- **F02** [documented] README.md lines 3-4 says: "Ledger is a small bookkeeping API. It stores entries in PostgreSQL and caches balances in Redis. It is deployed on Kubernetes."
  - `doc_38e28892024e68c5` README.md:3-4 — “Ledger is a small bookkeeping API. It stores entries in PostgreSQL and caches balances in Redis. It is deployed on Kubernetes.”

review: correct

## 6. monorepo — mission — documented (strong, check: supported)

> The README (README.md) is titled "Shop monorepo".

- **F01** [documented] The README (README.md) is titled "Shop monorepo".
  - `doc_320d304eec9c1936` README.md:1-1 — “# Shop monorepo”

review: correct

## 7. queue — journey — observed (strong, check: supported)

> Entry points in application code: 2 worker tasks.

- **F05** [observed] Entry points in application code: 2 worker tasks.
  - `ev_272954a0434dc744` worker/tasks.py:6-9
  - `ev_46e4fced36a7bd71` worker/tasks.py:11-13

review: correct

## 8. dhrv9023__reponnator — weak_points — not_established (none, check: supported)

> Analysis parsing failed for several story and UI components including ChapterSection, CinematicLoader, MetaphoreQuote, ModuleGrid, ParticleField, and StoryFooter.

- **F46** [gap] Not established (file): codeautopsy-web/src/components/Story/ChapterSection.tsx — parsing: missing.
  - `an_unknown_1` Blueprint unknown
- **F47** [gap] Not established (file): codeautopsy-web/src/components/Story/CinematicLoader.tsx — parsing: missing.
  - `an_unknown_2` Blueprint unknown
- **F48** [gap] Not established (file): codeautopsy-web/src/components/Story/MetaphoreQuote.tsx — parsing: missing.
  - `an_unknown_3` Blueprint unknown
- **F49** [gap] Not established (file): codeautopsy-web/src/components/Story/ModuleGrid.tsx — parsing: missing.
  - `an_unknown_4` Blueprint unknown
- **F50** [gap] Not established (file): codeautopsy-web/src/components/Story/ParticleField.tsx — parsing: missing.
  - `an_unknown_5` Blueprint unknown
- **F51** [gap] Not established (file): codeautopsy-web/src/components/Story/StoryFooter.tsx — parsing: missing.
  - `an_unknown_6` Blueprint unknown

review: overstated: says parsing "failed"; the fact says the parse output is "missing" (not the same thing). Not caught by Layer A or B.

## 9. dhrv9023__reponnator — characters — observed (strong, check: supported)

> Directories containing the highest counts of functions and classes are parsing, chunking, agent, and rag.

- **F32** [observed] The directories with the most functions and classes are codeautopsy/rag (190), codeautopsy/parsing (156), codeautopsy/chunking (141) and codeautopsy/agent (83).
  - `be_249fd00ea101c49b` codeautopsy/chunking/__init__.py:None-None
  - `be_4cbd9484c79d31bf` codeautopsy/rag/__init__.py:None-None
  - `be_530fe29374da1808` codeautopsy/parsing/__init__.py:None-None

review: correct

## 10. library — blueprint — observed (strong, check: supported)

> Component . is classified as library, with traits: packaged; it holds 1 function or class directly and contains 1 sub-component.

- **F05** [observed] Component . is classified as library, with traits: packaged; it holds 1 function or class directly and contains 1 sub-component.
  - `be_c1612d8e7a7de068` pyproject.toml:None-None

review: correct

## 11. monorepo — blueprint — observed (strong, check: supported)

> The analysis ingested 4 source files: 3 TypeScript and 1 Python.

- **F03** [observed] The analysis ingested 4 source files: 3 TypeScript and 1 Python.
  - `an_inventory` Ingested files by language

review: correct

## 12. misleading_readme — characters — observed (strong, check: supported)

> The repository root uses the sqlite3 client with SQLite as the database engine, showing read 1, transaction 1, and write 1 operations.

- **F11** [observed] The repository root uses the sqlite3 client (database engine SQLite; usage level operation); operations seen in code: read 1, transaction 1, write 1.
  - `ev_1b99506202613c4a` ledger/store.py:7-7
  - `ev_47dafbdfdb3deee3` ledger/store.py:5-5
  - `ev_60a4c28ee848a542` ledger/store.py:6-6

review: correct

## 13. library — blueprint — observed (strong, check: supported)

> README.md line 3 names Python, and the code shows it: Python source files and runtime python.

- **F08** [observed] README.md line 3 names Python, and the code shows it: Python source files and runtime python.
  - `doc_99e065f13cb8f0a1` README.md:3-3 — “mathx is a small library of math helpers for Python.”
  - `ev_a924096c0c396257` pyproject.toml:3-3

review: correct

## 14. misleading_readme — verdict — not_established (none, check: supported)

> Unresolved calls and uningested files remain, and the code uses SQLite instead of the PostgreSQL and Redis named in the documentation.

- **F14** [discrepancy] README.md line 3 names PostgreSQL, but no PostgreSQL client, dependency, configuration or framework was found in the analysed files. Data stores the code does use: SQLite.
  - `doc_4f6f878a3c541d85` README.md:3-3 — “Ledger is a small bookkeeping API. It stores entries in PostgreSQL and caches balances in Redis.”
  - `an_findings` Phase 2 finding totals
  - `ev_1b99506202613c4a` ledger/store.py:7-7
- **F15** [discrepancy] README.md line 3 names Redis, but no Redis client, dependency, configuration or framework was found in the analysed files. Data stores the code does use: SQLite.
  - `doc_4f6f878a3c541d85` README.md:3-3 — “Ledger is a small bookkeeping API. It stores entries in PostgreSQL and caches balances in Redis.”
  - `an_findings` Phase 2 finding totals
  - `ev_1b99506202613c4a` ledger/store.py:7-7
- **F16** [gap] Of 10 calls in the code, 3 were resolved with established evidence, 0 by inference and 7 stayed unresolved (the type of the object is not known statically: 5, the call goes into an imported library: 2). Unresolved calls are not drawn as relationships.
  - `an_calls` Call resolution totals
- **F17** [gap] 1 file of the repository was not ingested (empty file: 1); nothing in them was analysed.
  - `an_files` Ingested file inventory

review: correct

## 15. queue — mission — documented (strong, check: supported)

> The README (README.md) is titled "Reports".

- **F01** [documented] The README (README.md) is titled "Reports".
  - `doc_7f273d111c70b337` README.md:1-1 — “# Reports”

review: correct

## 16. library — verdict — observed (strong, check: supported)

> The analysed snapshot has 2 components, 0 verified entry points, 0 data store clients, 0 outside HTTP destinations and 0 messaging clients; the blueprint is complete.

- **F11** [observed] The analysed snapshot has 2 components, 0 verified entry points, 0 data store clients, 0 outside HTTP destinations and 0 messaging clients; the blueprint is complete.
  - `an_entities` Entity totals

review: correct

## 17. dhrv9023__reponnator — weak_points — not_established (none, check: supported)

> Tracing stops for nine routes that reach no system because 56 calls remain unresolved due to unknown object types or missing repository classes.

- **F21** [gap] For the 9 routes that reach no system, tracing stops: the functions they reach hold 56 unresolved calls; most often because the type of the object is not known statically (50), the class has no such method in the repository (6). Those routes may still read or write files or call code the analysis cannot follow.
  - `an_route_reach` Reach of every verified HTTP route in the static call graph

review: wrong detail: says "missing repository classes"; the fact says "the class has no such method in the repository". Not caught by Layer A or B.

## 18. monorepo — blueprint — observed (strong, check: supported)

> Component frontend is classified as frontend, with traits: ui, packaged, containerized; it holds 0 functions and classes directly and contains 1 sub-component.

- **F05** [observed] Component frontend is classified as frontend, with traits: ui, packaged, containerized; it holds 0 functions and classes directly and contains 1 sub-component.
  - `be_345c3a7dc08c8dfb` frontend/package.json:None-None
  - `be_50b8d8129e1a2723` frontend/src/main.tsx:4-4
  - `ev_8cb9d1c2ba433166` docker-compose.yml:4-6

review: correct

## 19. dhrv9023__reponnator — blueprint — observed (strong, check: supported)

> Static analysis ingested 152 source files consisting of 109 Python, 38 TypeScript, 3 JavaScript, and 2 Shell files.

- **F09** [observed] The analysis ingested 152 source files: 109 Python, 38 TypeScript, 3 JavaScript and 2 Shell.
  - `an_inventory` Ingested files by language

review: correct

## 20. external_http — journey — observed (strong, check: supported)

> Route POST /orders reaches sqlite3 and api.payments.example.com through established calls.

- **F09** [observed] Route POST /orders (app/main.py) reaches sqlite3 (SQLite) and api.payments.example.com through established calls.
  - `ev_742c2727c4974e8a` app/main.py:6-8
  - `ev_a2a93d84af8d1046` app/services.py:11-11
  - `ev_d710182a67f5717c` app/services.py:6-6

review: correct

## 21. misleading_readme — weak_points — not_established (none, check: supported)

> For the route that reaches no system, tracing stops because its functions hold 1 unresolved call where the object type is not known statically.

- **F09** [gap] For the route that reaches no system, tracing stops: the functions it reaches hold 1 unresolved call; most often because the type of the object is not known statically (1). That route may still read or write files or call code the analysis cannot follow.
  - `an_route_reach` Reach of every verified HTTP route in the static call graph

review: correct

## 22. monorepo — journey — observed (moderate, check: supported)

> 1 HTTP request in frontend/src/api matches exactly one route in backend/shop by method and path. This link is inferred: the code names an address but cannot show which server answers there.

- **F08** [observed] 1 HTTP request in frontend/src/api matches exactly one route in backend/shop by method and path. This link is inferred: the code names an address but cannot show which server answers there.
  - `ev_dad5e239b0b36cb2` frontend/src/api/orders.ts:2-2
  - `ev_de28807bb6a3d87b` backend/shop/web.py:5-7

review: correct

## 23. queue — blueprint — observed (strong, check: supported)

> Component . is classified as worker, with traits: worker, containerized; it holds 0 functions and classes directly and contains 2 sub-components.

- **F04** [observed] Component . is classified as worker, with traits: worker, containerized; it holds 0 functions and classes directly and contains 2 sub-components.
  - `be_4f8c936f722ca03b` requirements.txt:None-None
  - `ev_272954a0434dc744` worker/tasks.py:6-9
  - `ev_46e4fced36a7bd71` worker/tasks.py:11-13

review: correct

## 24. external_http — mission — documented (strong, check: supported)

> The README says that the project is an Order API built with FastAPI, where orders are saved to SQLite and charged through the payments API.

- **F02** [documented] README.md line 3 says: "Order API built with FastAPI. Orders are saved to SQLite and charged through the payments API."
  - `doc_6f17ed79c704f8d5` README.md:3-3 — “Order API built with FastAPI. Orders are saved to SQLite and charged through the payments API.”

review: correct

## 25. dhrv9023__reponnator — characters — observed (strong, check: supported)

> The backend uses ChromaDB and two SQLite clients, namely aiosqlite and sqlite3, for database operations.

- **F27** [observed] codeautopsy uses the ChromaDB client (database engine ChromaDB; usage level operation); operations seen in code: delete 1, read 1.
  - `ev_0b1811b429ebb536` codeautopsy/requirements.txt:41-41
  - `ev_754070a3bd7a5de4` codeautopsy/chunking/vector_store.py:124-124
  - `ev_aa573d5d7cbcd0ed` codeautopsy/chunking/vector_store.py:50-50
- **F28** [observed] codeautopsy uses the aiosqlite client (database engine SQLite; usage level operation); operations seen in code: config 1, delete 1, read 3, schema 1, transaction 6, update 5, write 1.
  - `ev_184364189d5eeef3` codeautopsy/api/services/job_manager.py:351-351
  - `ev_21d458a845b1214d` codeautopsy/api/services/job_manager.py:256-263
  - `ev_232b4d8e6065bcb0` codeautopsy/api/services/job_manager.py:480-486
- **F29** [observed] codeautopsy uses the sqlite3 client (database engine SQLite; usage level operation); operations seen in code: config 2, delete 5, read 5, schema 2, transaction 13, update 1, write 3.
  - `ev_0585c2cb5a721286` codeautopsy/chunking/embedding_cache.py:267-267
  - `ev_0fab3a4d81be15b8` codeautopsy/chunking/chunk_registry.py:187-187
  - `ev_1d6df98eea791617` codeautopsy/chunking/embedding_cache.py:133-136

review: correct

## 26. dhrv9023__reponnator — choices — observed (strong, check: supported)

> Manifests declare dependencies like Tailwind CSS and LangChain that are declared rather than imported in the codebase.

- **F16** [observed] Framework Tailwind CSS (ui framework) is declared as a dependency but not imported in code in codeautopsy-web.
  - `ev_5ccd503d3d7b2140` codeautopsy-web/package.json:28-28
- **F17** [observed] Framework LangChain (ai framework) is declared as a dependency but not imported in code in codeautopsy.
  - `ev_20024d3e151553f5` codeautopsy/requirements.txt:60-60

review: correct

## 27. external_http — weak_points — not_established (none, check: supported)

> Of 9 calls in the code, 3 were resolved with established evidence and 6 stayed unresolved, and static analysis proves nothing about what runs in production.

- **F17** [gap] Of 9 calls in the code, 3 were resolved with established evidence, 0 by inference and 6 stayed unresolved (the call goes into an imported library: 3, the type of the object is not known statically: 3). Unresolved calls are not drawn as relationships.
  - `an_calls` Call resolution totals
- **F18** [gap] Static analysis only: nothing was executed, so nothing here proves what runs in production.
  - `an_limitations` Analysis limitations

review: correct

## 28. dhrv9023__reponnator — mission — documented (strong, check: supported)

> The README states that the tool answers why code was built this way rather than what it does.

- **F02** [documented] README.md line 8 says: "Most tools answer _"What does this code do?"_ — this one answers _"Why was it built this way?"_"
  - `doc_9d190940d581e6c7` README.md:8-8 — “Most tools answer _"What does this code do?"_ — this one answers _"Why was it built this way?"_”

review: correct

## 29. queue — journey — not_established (none, check: supported)

> No verified HTTP route was found in application code, so no request journey can be traced from an HTTP endpoint.

- **F06** [gap] No verified HTTP route was found in application code, so no request journey can be traced from an HTTP endpoint.
  - `an_entities` Entity totals

review: correct

## 30. queue — characters — observed (strong, check: supported)

> Messaging client Celery on Redis, usage level operation.

- **F10** [observed] Messaging client Celery on Redis, usage level operation.
  - `ev_272954a0434dc744` worker/tasks.py:6-9
  - `ev_46e4fced36a7bd71` worker/tasks.py:11-13
  - `ev_d4638a31881995e5` web/api.py:4-4

review: correct
