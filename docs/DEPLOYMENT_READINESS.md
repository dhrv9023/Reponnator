# Deployment readiness

State of 2026-12-26. Nothing has been deployed. Background on the risks: [SECURITY.md](SECURITY.md).

## Verdict by mode

| Mode | Verdict |
|---|---|
| **Local, one user** | **Ready with limitations** |
| **Private demo on a server** | **Blocked** until access control is put in front of it (below), then ready with limitations |
| **Public service with several users** | **Blocked** |

## Local, one user

Tested: a clean install from the documented steps (Python packages 5 min 48 s, then `npm ci` and a build), analyses of five repositories, and `docker compose` with Ollama on the host.

**Without Docker:** follow [DEVELOPMENT_GUIDE.md](DEVELOPMENT_GUIDE.md).

**With Docker:**
1. Install Ollama on the host and run `ollama pull phi4-mini`.
2. Optional: `cp codeautopsy/.env.example codeautopsy/.env`, for example to add a `GITHUB_TOKEN`. Without it the containers use Ollama and `phi4-mini`.
3. `docker compose up --build`, then open <http://localhost>.

The build took about 7 minutes. The images need 3.2 GB (backend) and 0.1 GB (frontend). Only Windows with Docker Desktop was tested. On Linux, Ollama must also listen on the Docker bridge.

**Limitations to accept:** answers can be wrong ([ANSWER_QUALITY_EVALUATION.md](../project-records/evaluation/ANSWER_QUALITY_EVALUATION.md)); without a `GITHUB_TOKEN`, GitHub allows 60 requests an hour; large repositories take minutes.

## What it needs

| | |
|---|---|
| Memory | about 2 GB for the backend, and 4.2 GB of GPU memory for `phi4-mini` (2.3 GB for `qwen2.5:3b`). With less, a part runs on the processor and answers are slower. Without a GPU answers will be much slower (not measured) |
| Disk | Python environment or image 3 GB, models 0.7 GB plus the Ollama model, about 100 MB for a repository of 600 files |
| Network | GitHub; Hugging Face on first use; a cloud model only if one is configured |
| Processes | one backend process. Jobs run inside it, so do not start several workers |

| Variable | Needed | Meaning |
|---|---|---|
| `LLM_PROVIDER`, `OLLAMA_MODEL` | for answers | default `ollama` and `phi4-mini`, which keep questions and code on the machine |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | no | only for `LLM_PROVIDER=gemini`. Questions and code then go to Google; every user is asked once per browser tab |
| `OLLAMA_BASE_URL` | in a container | set by `docker-compose.yml` |
| `GITHUB_TOKEN` | no | use one without access to private repositories |
| `CODEAUTOPSY_ADMIN_TOKEN` | only to delete | 16 or more characters |
| `ALLOWED_HOSTS`, `CORS_ORIGINS` | on a server | its host name and address |
| `CODEAUTOPSY_DATA_ROOT` | no | where data is stored (default `codeautopsy/data`) |
| `VITE_API_BASE` | when building the frontend | address of the API |

**Health check:** `GET /api/health`. It shows that the server is up. The field `answers` says whether the language model can answer: `ready`, `missing` (not installed), `unavailable` (Ollama does not respond) or `no_key`. `answer_help` says what to do. A cloud provider is not contacted; only its key is checked.

**Data and backup:** everything is in the data folder: repositories, vectors (`chroma_db`), jobs and conversations. Stop the server and copy the folder. All but the conversations can be produced again.

## Private demo on a server

| Blocker | Why |
|---|---|
| No login | Everyone who reaches the API can analyse, ask, and read every stored repository and the list of jobs |
| No encryption | The containers speak plain HTTP |

**Steps, in order:**
1. Put a VPN, or a reverse proxy with login and HTTPS, in front of the frontend. Do not publish port 8000.
2. Set `ALLOWED_HOSTS` and `CORS_ORIGINS` to the public name.
3. Use no `GITHUB_TOKEN`, or one that cannot read private repositories.
4. Give the containers memory limits, and run the backend as a user other than root.
5. Update the pinned Python packages and run the tests again.
6. Analyse the demo repositories beforehand and ask every demo question once.
7. Have a machine with a GPU, or accept slow answers. A cloud model would send code from the repository to its provider.

This has not been tried on a real server. After these steps it suits a few people who trust each other; they would still share all repositories.

## Public service

Missing, and each one blocks: accounts, separation of users' data, limits per user, a limit on parallel jobs and questions, a job queue outside the web process, quotas for storage and models, deleting one's own data, monitoring, updated dependencies, and an independent security review. This is a separate project, not a configuration change.

## Not supported

Several backend processes or machines, serverless hosting (jobs run for minutes and need a disk), private repositories for more than one user, and GitHub Enterprise.
