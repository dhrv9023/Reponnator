# Example story: the misleading-README fixture

Written by `RestatingModel`, a scripted stand-in (not a language model), with four deliberately wrong claims added and a verifier that accepts everything.
Status `complete`, 20 claims, 3 rejected.

## 01 The Mission

- **documented** (strong): The README (README.md) is titled "Ledger".
- **documented** (strong): README.md lines 3-4 says: "Ledger is a small bookkeeping API. It stores entries in PostgreSQL and caches balances in Redis. It is deployed on Kubernetes."
- **documented** (strong): README.md line 8 says: "Start the server and POST an entry to /entries."

## 02 The Blueprint

- **observed** (strong): The analysis ingested 2 source files: 2 Python.
- **observed** (strong): Component . is classified as backend, with traits: http api; it holds 0 functions and classes directly and contains 1 sub-component.
- **observed** (strong): Framework Flask (web framework) is initialized in the repository root.

## 03 The Journey

- **observed** (strong): Entry points in application code: 1 application init and 2 http routes.
- **observed** (strong): Of 2 verified HTTP routes, 1 reach a data store, queue or outside service through established calls only, 0 more reach one only through at least one inferred call, and 1 reach none in the static call graph.
- **not_established** (none): For the route that reaches no system, tracing stops: the functions it reaches hold 1 unresolved call; most often because the type of the object is not known statically (1). That route may still read or write files or call code the analysis cannot follow.
- **observed** (strong): Route GET /entries (ledger/app.py) reaches sqlite3 (SQLite) through established calls.

## 04 The Characters

- **observed** (strong): The repository root uses the sqlite3 client (database engine SQLite; usage level operation); operations seen in code: read 1, transaction 1, write 1.
- **observed** (strong): The sqlite3 client with the SQLite engine encrypts every entry.

## 05 The Engineering Choices

- **observed** (strong): Manifests declare 1 dependency: 1 initialized.
- **observed** (strong): README.md line 4 names Kubernetes, but no Kubernetes client, dependency, configuration or framework was found in the analysed files.
- **observed** (strong): README.md line 3 names PostgreSQL, but no PostgreSQL client, dependency, configuration or framework was found in the analysed files. Data stores the code does use: SQLite.
- **observed** (strong): README.md line 3 names Redis, but no Redis client, dependency, configuration or framework was found in the analysed files. Data stores the code does use: SQLite.

## 06 The Weak Points and Unknowns

- **not_established** (none): Of 10 calls in the code, 3 were resolved with established evidence, 0 by inference and 7 stayed unresolved (the type of the object is not known statically: 5, the call goes into an imported library: 2). Unresolved calls are not drawn as relationships.
- **not_established** (none): 1 file of the repository was not ingested (empty file: 1); nothing in them was analysed.
- **not_established** (none): Static analysis only: nothing was executed, so nothing here proves what runs in production.

## 07 The Verdict

- **observed** (strong): The analysed snapshot has 2 components, 3 verified entry points, 1 data store client, 0 outside HTTP destinations and 0 messaging clients; the blueprint is complete.

## Rejected

- “Ledger is deployed on Kubernetes.” — observed claim cites documentation; documentation is not an observation of the code
- “The code caches balances in Redis.” — names Redis, which no cited fact contains; shares no subject word or number with the cited facts
- “The code stores its entries in PostgreSQL.” — names PostgreSQL, which no cited fact contains; names PostgreSQL, which no cited fact contains
