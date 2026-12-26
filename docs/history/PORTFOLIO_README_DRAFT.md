> Draft for the project's README. The current `README.md` was not changed.

# CodeAutopsy

Ask questions about a GitHub repository and check every answer against the code.

You paste the address of a public repository. CodeAutopsy downloads one fixed commit, analyses it without running it, and shows an overview. Then you can ask questions. Each answer lists the files and lines it was based on, and one click opens them.

**Status:** a portfolio project for local use by one person. It has no login and must not be exposed to a network. See [Security](docs/SECURITY.md) and [Deployment](docs/DEPLOYMENT_READINESS.md).

## What it does

- **Overview:** what the project does, its technologies, and where to start reading. It is assembled from facts in the code, without a language model.
- **Questions and follow-ups** with sources that open beside the answer.
- **It can say no.** If the code does not contain the answer, it says so.
- **Local if you want.** With Ollama, questions and code stay on your machine.

## How it works

```
GitHub ─ fixed commit ─ syntax tree ─┬─ facts ─ overview
                                     └─ chunks ─ search index ─┐
question ─ rewritten if it is a follow-up ─ keyword + vector search ─ local model ─ checks ─ answer + sources
```

| Step | With | Why |
|---|---|---|
| Parse | Tree-sitter (Python, JavaScript, TypeScript, Java, Go, Rust, C/C++) | whole functions and exact line numbers |
| Search | BM25 and MiniLM vectors in ChromaDB, merged by rank | developers ask with names and with descriptions |
| Answer | Ollama, Gemini or Groq | the evaluation used `qwen2.5:3b` |
| Sources | built by code, not by the model | a source cannot be invented |
| Check | literal comparison and a small entailment model | warns about statements it cannot confirm |

Backend: Python 3.12, FastAPI. Frontend: React 18, TypeScript, Vite. More in [AI engineering overview](docs/AI_ENGINEERING_OVERVIEW.md).

## How good are the answers?

29 new questions about five repositories, written before the run, each statement compared with the source:

| | |
|---|---|
| Sources that exist at the commit | 121 of 121 |
| Main answer right / partly / wrong | 20 / 4 / 1 of 25 |
| Unanswerable questions refused | 4 of 4 |
| Answers with at least one wrong or unsupported detail | 12 of 25 |

The set is small and was judged by an AI assistant, not by people. **Read the sources, not only the answer.** Method and mistakes: [Answer quality](docs/ANSWER_QUALITY_EVALUATION.md).

On a laptop with a 4 GB GPU, answers took 2.5–31 s, with a median of 10 s. Analysing a repository of 39 files took 27 s, and one of 619 files over 7 minutes. Details: [Performance](docs/PERFORMANCE_AND_RELIABILITY.md).

## Run it

You need Python 3.12, Node, and [Ollama](https://ollama.com) (or a Gemini or Groq key).

```bash
ollama pull qwen2.5:3b

cd codeautopsy
python3.12 -m venv venv                      # Windows: py -V:3.12 -m venv venv
source venv/bin/activate                     # Windows: .\venv\Scripts\Activate.ps1
pip install torch==2.3.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cp .env.example .env                         # set LLM_PROVIDER=ollama and OLLAMA_MODEL=qwen2.5:3b
python -m uvicorn api.main:app --port 8000

cd codeautopsy-web                           # in a second terminal
npm ci
npm run dev                                  # http://localhost:5173
```

Or, with Ollama on the host and `codeautopsy/.env` filled in: `docker compose up --build`, then <http://localhost>.

The first analysis and the first question download about 90 MB and 570 MB of models.

## Tests

```bash
codeautopsy/venv/bin/python -m pytest        # Windows: codeautopsy\venv\Scripts\python.exe
```

1,311 tests passed on 2026-12-25 on Windows. Browser checks are described in the [development guide](docs/DEVELOPMENT_GUIDE.md).

## Limits

- Answers can be wrong, also without a warning. Functions with the same name in different files get mixed up.
- Nothing is executed, so behaviour that depends on configuration or data is not seen.
- Without a `GITHUB_TOKEN`, GitHub allows 60 requests an hour.
- One process, no accounts, no limit on parallel work.

## Screenshots

*To be added. See the list in [Demo script](docs/DEMO_SCRIPT.md).*

## Licence

*Not chosen yet. Without one, others may read the code but not reuse it.*
