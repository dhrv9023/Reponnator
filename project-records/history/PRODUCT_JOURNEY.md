# Product journey

How a repository goes from a URL to evidence a developer can check.

| Step | Screen (`?view=`) | API |
| --- | --- | --- |
| Submit | `hero` | `GET /api/repos` (recent repositories) |
| Repositories | `repos` | `GET /api/repos`, `GET /api/jobs` (status of each, `app/repoStatus.ts`) |
| Analyse | `ingestion&source=<url>` | `POST /api/repos/ingest`, `/api/parse`, `/api/chunk`, polled via `GET /api/jobs/{id}` |
| Overview | `overview&repo=<owner__repo>` | `GET /api/repos/{key}`, `/api/architecture/{key}/brief` |
| Ask your Codebase | `workspace` | `POST /api/qa` |
| Source panel | opens over either | `GET /api/repos/{key}/source` |
| Structure and dependency map (secondary) | `architecture` | `/api/architecture/{key}`, `/evidence`, `/source`, `/search` |
| Detailed report (secondary) | `story` | `GET /api/story/{key}`, `POST /api/story` on request |

## Behaviour to know about

- Every screen except `hero` is inside `.app` with `app/AppHeader.tsx`; the design tokens are in `app/tokens.css`. The homepage keeps its own navigation and `index.css`.
- A screen that needs a repository and has none shows the repositories page.
- Fetch and analyse are required. If indexing fails, the Overview still works. No analysis stage needs a language model. Without one, questions return search results only (`mode: evidence_only`, with a `reason`) and the report is facts-only.
- A conversation is kept per repository in the browser tab. A new analysis drops it, because its line numbers would be old.
- Jobs left queued or running by a server restart are marked failed at startup.
- `source` is used in the address because Vite reserves the `url` query parameter.
- The older name-matched call graph is no longer part of the interface. `components/Workspace.tsx` and `/api/diagram` remain in the tree, unused by the app.

## Checking the journey in a browser

```bash
# terminal 1: a throwaway data folder
cd codeautopsy && CODEAUTOPSY_DATA_ROOT=/path/to/empty/folder python -m uvicorn api.main:app --port 8000
# terminal 2
cd codeautopsy-web && npm run dev
# terminal 3 (downloads the repository from GitHub)
cd codeautopsy-web && node scripts/journey-check.mjs http://localhost:5173 https://github.com/pallets/itsdangerous
```

API-level coverage with the download stubbed: `codeautopsy/tests/test_product_journey.py`.

## Known limits

- Anonymous GitHub access allows 60 API requests an hour. When they are nearly used up, the analysis stops and says when to try again.
- One backend process runs jobs in-process; a restart interrupts them.
- The frontend's API address is set when it is built (`VITE_API_BASE`, default `http://localhost:8000/api`).
