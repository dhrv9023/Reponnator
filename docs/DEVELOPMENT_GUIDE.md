# Development guide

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
cd codeautopsy-web && npm run build && npx eslint src/academy
```
Some older tests load embedding models and are slow on first run.

## Adding or updating an Academy page
1. Content lives in `codeautopsy-web/src/academy/content/*.ts` as typed blocks (`h2`, `p`, `code`, `diagram`, `qa`, `quiz`, …).
2. Register the page in `src/academy/registry.ts`.
3. Planned phases use the `planned()` helper in `future.ts`. When a phase is implemented replace its entry with a full page written from the real code and tests, then set `status: 'implemented'` and `syncedWith`.
4. Every implemented page must contain sections A–H (intro, concepts, architecture, code walkthrough, decisions, testing, interview prep, self-assessment) and only real test results.

## Conventions
- Docstrings explain **why** and the data contract, not what the line does.
- Do not report a test as passing unless it was run; quote date + command.
- Never run destructive tests against `data/repos/`.
