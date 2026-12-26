# Development guide

## Setup
Python **3.12** (the Dockerfile's version; the pinned torch and tree-sitter wheels do not exist for 3.15) and Node.
```powershell
# Windows PowerShell, from the repository root
cd codeautopsy
py -V:3.12 -m venv venv
.\venv\Scripts\python.exe -m pip install torch==2.3.0 --index-url https://download.pytorch.org/whl/cpu
.\venv\Scripts\python.exe -m pip install -r requirements.txt
cd ..\codeautopsy-web
npm ci
```
Then copy `codeautopsy/.env.example` to `codeautopsy/.env`. Empty values are fine: answers come from `phi4-mini` in Ollama. Run `ollama pull phi4-mini` once. The first analysis downloads the embedding model (about 90 MB) and the first question the checking model (about 570 MB).

On Linux/macOS the interpreter is `venv/bin/python`. `start.sh` uses that path, so it does not work on Windows.

## Run
```bash
# backend
cd codeautopsy && python -m uvicorn api.main:app --reload --port 8000
# frontend
cd codeautopsy-web && npm install && npm run dev
```
Academy: open the app and choose **Academy** in the navbar, or `?view=academy&page=<slug>`.

## Test
```bash
codeautopsy/venv/Scripts/python.exe -m pytest codeautopsy/tests/test_phase0_graph.py codeautopsy/tests/test_phase1a_metrics.py -q
cd codeautopsy-web && npm run build && npm run lint && npm test   # the tests need Node 22.18 or later
```
Full suite: `codeautopsy/venv/Scripts/python.exe -m pytest` from the repository root. No ingested repository, server or API key is needed; the first run downloads the `all-MiniLM-L6-v2` embedding model.

`tests/conftest.py` points all data and the answer cache at a temporary folder, blanks the LLM API keys and refuses writes (including ChromaDB) to `codeautopsy/data`. The RAG integration tests build their own repository (`tests/rag_fixtures.py`) with a fake LLM.

## Browser check
Start the fixture backend (temporary data, a labelled stand-in model, no key) and a frontend, then run the check:
```bash
cd codeautopsy && python -m tests.browser_server        # terminal 1 (port 8000)
cd codeautopsy-web && npm run dev                        # terminal 2
cd codeautopsy-web && node scripts/browser-check.mjs http://localhost:5173 acme__monorepo [screenshot-dir]
```
Needs Chrome (`CHROME_PATH` to override) and Node 22+. It checks the Story layout at desktop and mobile sizes in both themes, Back/Forward/refresh on deep links, claim → architecture → source, and that the Help chat talks only to the backend.

The whole journey (analysis, overview, questions, follow-up, sources, failures, phone width) runs against a real backend and downloads a repository. Give that backend a temporary data folder:
```bash
cd codeautopsy-web && node scripts/journey-check.mjs http://localhost:5173 https://github.com/pallets/itsdangerous [screenshot-dir] [key of a second analysed repository]
```

## Questions through the real app
`eval/in_app/` holds an invented repository and 17 questions with expected answers. It uses a temporary data folder:
```bash
cd codeautopsy && python -m eval.in_app.run ollama
cd codeautopsy && python -m eval.in_app.run gemini --i-agree-to-send   # sends the invented code to Google; needs GEMINI_API_KEY
```

## Dependency audit
`cd codeautopsy-web && npm audit` (all) and `npm audit --omit=dev` (what ships to users). Both only read. Review before any `npm audit fix`.

## Secrets
Anything prefixed `VITE_` or `REACT_APP_` is copied into the public JavaScript bundle. Keep LLM keys in `codeautopsy/.env` (backend) only.

| Variable in `codeautopsy/.env` | Effect when missing |
|---|---|
| `LLM_PROVIDER`, `OLLAMA_MODEL` | `ollama`, `phi4-mini` |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Only used with `LLM_PROVIDER=gemini`; the model is then `gemini-3.5-flash-lite` |
| `GROQ_API_KEY` (and optional `GROQ_MODEL`) | Help chat answers 503 |
| `CODEAUTOPSY_ADMIN_TOKEN` (16+ characters) | Repository deletion is disabled (403) |
| `OLLAMA_BASE_URL` | `http://localhost:11434` |
| `ALLOWED_HOSTS` | Only `localhost`, `127.0.0.1` and `[::1]` are answered |
| `CORS_ORIGINS` | Only local development pages may use the API |

The frontend reads one variable **at build time**: `VITE_API_BASE` (default `http://localhost:8000/api`; the Docker image uses `/api`). It is an address, not a secret.

Token generation and the delete request are in [SECURITY.md](SECURITY.md). Restart the backend after editing `.env`.

## Adding or updating an Academy page
1. Content lives in `codeautopsy-web/src/academy/content/*.ts` as typed blocks (`h2`, `p`, `code`, `diagram`, `qa`, `quiz`, …).
2. Register the page in `src/academy/registry.ts`.
3. Planned phases use the `planned()` helper in `future.ts`. When a phase is implemented replace its entry with a full page written from the real code and tests, then set `status: 'implemented'` and `syncedWith`.
4. Every implemented page must contain sections A–H (intro, concepts, architecture, code walkthrough, decisions, testing, interview prep, self-assessment) and only real test results.

## Conventions
- Docstrings explain **why** and the data contract, not what the line does.
- Do not report a test as passing unless it was run; quote date + command.
- Never run destructive tests against `data/repos/`.
