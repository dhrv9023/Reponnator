# Security notes

**The application is not production-ready.** The problems marked "Fixed" have regression tests, but no independent security review has been done and the risks under "Still open" remain. What this means for each way of running it is in [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md).

## Local development only
Most endpoints have no authentication, so the servers must not be reachable from a network. `uvicorn` (README, `start.sh`) and
Vite listen on loopback by default; `python api/main.py` and the ports in `docker-compose.yml` are bound to `127.0.0.1`.
Do not start either with `--host 0.0.0.0`. The `Dockerfile` itself listens on all interfaces inside its container: running
that image with `-p 8000:8000` exposes it.

## Fixed: other web pages could use the API
A page open in the same browser could send requests to `localhost:8000`, and a hostile domain that resolves to `127.0.0.1` could read the answers (DNS rebinding). `api/middleware/request_origin.py` now refuses, with 403:

- a request for a host name not in `ALLOWED_HOSTS` (default: `localhost`, `127.0.0.1`, `[::1]`);
- a `POST`, `PUT`, `PATCH` or `DELETE` whose `Origin` is not in `CORS_ORIGINS` or the server itself.

This is not a login. A program that sends no `Origin` still has full access. Tests: `tests/test_request_origin.py`.

## Limits on what one request can cost
| Limit | Value |
|---|---|
| Question, repository address, branch | 4,000, 500 and 255 characters |
| Source downloaded for one repository | 50 MB, checked against the sizes GitHub lists before anything is downloaded |
| Parsing one file | 30 seconds, on every platform |
| Waiting for GitHub's hourly quota | 60 seconds; a longer wait ends the job with a reason |

There is no limit on how many jobs or questions run at once.

## Fixed: path traversal in repository deletion
`DELETE /api/repos/%2E%2E` decodes to `repo_key = ".."`. The handler joined it to the data folder and called `shutil.rmtree`, which removed the parent of the repository store. It also needed no credentials.

Every route that turns a `repo_key` into a path now uses `api/repo_paths.py:repo_folder`, which rejects before touching the disk:

1. **Format:** `owner__repo` only. No `.`/`..`, separators, trailing dot or space, control characters.
2. **Containment:** the *resolved* path must be a direct child of the storage root. Comparing resolved paths catches what a string prefix check misses.
3. **Links:** symlinks and Windows junctions are refused.

A rejected key returns 404. Tests: `tests/test_security_repo_paths.py` (raw requests against a real server, canary files outside the target).

## Deletion needs a token
`DELETE /api/repos/{repo_key}` requires `Authorization: Bearer <token>` matching the server's `CODEAUTOPSY_ADMIN_TOKEN` (`api/auth.py`, constant-time comparison).

| Situation | Response |
|---|---|
| Token not configured, or shorter than 16 characters | 403 (deletion disabled) |
| Missing or wrong token | 401 |
| Valid token | 204 |

To enable it locally, put a token in `codeautopsy/.env` and restart:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
# CODEAUTOPSY_ADMIN_TOKEN=<that value>
curl -X DELETE -H "Authorization: Bearer <that value>" http://localhost:8000/api/repos/owner__repo
```

Deleting a repository also removes its vectors (which hold its code) and its cached answers.

The frontend has no delete button and must not be given this token.

## Fixed: Groq key in the browser
The Help chat called Groq directly with `VITE_GROQ_API_KEY`. It now calls `POST /api/help/ask {"question": "..."}`; the server holds `GROQ_API_KEY` and the system prompt (`api/help_knowledge.md`). Without a key it answers 503.

**`VITE_` values are not secrets.** Vite writes them into the JavaScript bundle at build time, where anyone can read them. So does the `REACT_APP_` convention in other tools.

**If a bundle built with a real key was ever published or shared, revoke that key in the Groq console.** Removing the code does not recall copies already served.

## What leaves the computer
| Destination | When | What |
|---|---|---|
| GitHub | an analysis | the name of the repository |
| Hugging Face | once, for the three small models | nothing of yours |
| GitHub (NLTK) | once, for word lists | nothing of yours |
| Google or Groq | only with `LLM_PROVIDER=gemini` or `groq`, a key, and your consent | the question and the code found for it. Consent is asked per browser tab, and in the command line per start |
| Groq | the help chat, if `GROQ_API_KEY` is set | what you type there. No repository code |
| EmailJS | the help form, if you send it | what you type there |

**Fixed:** ChromaDB sent usage statistics to PostHog at every start, and NLTK asked GitHub. With local answers, a test that blocked every outside connection now records none.

**Fixed:** the answer step ignored `GEMINI_MODEL`, asked an older cloud model, and went on to Groq when that failed. Now only the configured model is asked.

Consent is a reminder for the person at the keyboard, not access control: a program that calls the API can send it itself.

**API keys** belong in `codeautopsy/.env` only, which Git and Docker ignore. Keys are not logged, and error messages do not contain them. If a key was ever pasted into a chat, a document or a commit, revoke it at the provider and create a new one.

## Still open
| Risk | Detail |
|---|---|
| Most write and LLM endpoints have no authentication | Anyone who can reach the server can ingest, parse, chunk (including `force` overwrite), ask questions and generate stories, spending the server's LLM quota and disk |
| `/api/help/ask` is public | Capped at 10 requests a minute per server process, shared by all users; not a per-user limit |
| Dependency advisories | `npm audit` reports findings in development dependencies (none with `--omit=dev` when checked) |
| Prompt injection | Repository text reaches the LLM. The prompt says it is data and must not be obeyed. In a small test (12 answers each) planted advice was passed on once without that rule and never with it, which is not proof. The model has no tools and no access to other repositories, so the harm is a misleading answer. Quoted README text is shown as written |
| Private repositories | With a `GITHUB_TOKEN` that can read private repositories, everybody who can reach the server can analyse and read them |
| Python dependencies | Pinned to older versions. `pip-audit` lists advisories for 20 of 153 installed packages. The affected features (form uploads, serving static files, a Chroma server, loading untrusted models or checkpoints) are not used by this application, as far as a search of the code shows. Update them before any use beyond one trusted user |
| Error text | A failed job can show the raw message of an internal error |
| Container | The backend image runs as root |
| Deletion is partial on failure | If another process holds a file open, `rmtree` can stop half-way and return 500 |
| Retrieval confidence is uncalibrated (answers are `medium` or `low`; neither verifies relevance) | See [RERANKER_INVESTIGATION.md](../project-records/evaluation/RERANKER_INVESTIGATION.md) |

Before any public deployment: put authentication and rate limits in front of the whole API, and have the application reviewed.
