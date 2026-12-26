# CodeAutopsy

Ask questions about a GitHub repository and check every answer against the code.

You paste the address of a public repository. CodeAutopsy downloads one fixed commit, analyses it without running it, and shows an overview. Then you can ask questions. Each answer lists the files and lines it was based on, and one click opens them.

**Status:** a portfolio project for local use by one person. It has no login and must not be exposed to a network. See [Security](docs/SECURITY.md) and [Deployment](docs/DEPLOYMENT_READINESS.md).

## What it does

- **Overview:** what the project does, its technologies, and where to start reading. It is assembled from facts in the code, without a language model.
- **Questions and follow-ups** with sources that open beside the answer.
- **It can say no.** If the code does not contain the answer, it usually says so.
- **Local by default.** With Ollama, questions and code stay on your machine. A cloud model is optional, and the app asks before it sends anything.

## How it works

```
GitHub ─ fixed commit ─ syntax tree ─┬─ facts ─ overview
                                     └─ chunks ─ search index ─┐
question ─ rewritten if it is a follow-up ─ keyword + vector search ─ language model ─ checks ─ answer + sources
```

| Step | With | Why |
|---|---|---|
| Parse | Tree-sitter (Python, JavaScript, TypeScript, Java, Go, Rust, C/C++) | whole functions and exact line numbers |
| Search | BM25 and MiniLM vectors in ChromaDB, merged by rank | developers ask with names and with descriptions |
| Answer | `phi4-mini` in Ollama; Gemini or Groq if you choose | the best local model tested |
| Sources | built by code, not by the model | a source cannot be invented |
| Check | literal comparison and a small entailment model | warns about statements it cannot confirm |

Backend: Python 3.12, FastAPI. Frontend: React 18, TypeScript, Vite. **The full explanation** of every part is in the [complete guide](docs/COMPLETE_GUIDE.md). For a first explanation without technical words read [Explain it](docs/EXPLAIN_IT.md); how it came about is in [the full story](docs/THE_FULL_STORY.md). All of it is also a small website: open `docs/site/index.html` in a browser.

## How good are the answers?

45 questions about three repositories that the project had never been tuned on. They were sealed before the run and graded without knowing which version had answered:

| Local model | Right | Partly right | Wrong |
|---|---|---|---|
| `phi4-mini` (recommended) | **30** | 4 | 11 |
| `qwen2.5:3b` (smaller, faster) | 24 | 9 | 12 |

So about one answer in three is not fully right, sometimes without a warning. The set is small and was written and graded by an AI assistant, not by people. **Read the sources, not only the answer.** Every question and every failed idea is listed in [Answer quality results](project-records/evaluation/ANSWER_QUALITY_RESULTS.md); the known weak spots are in [Remaining issues](docs/REMAINING_CORRECTNESS_ISSUES.md).

On a laptop with a 4 GB GPU, `phi4-mini` answered in 7 s at the median. One answer in twenty took about 20 s. Analysing a repository of 39 files took 27 s, and one of 619 files over 7 minutes. Details: [Performance](project-records/PERFORMANCE_AND_RELIABILITY.md).

## Run it

You need Python 3.12, Node, and [Ollama](https://ollama.com).

```bash
ollama pull phi4-mini

cd codeautopsy
python3.12 -m venv venv                      # Windows: py -V:3.12 -m venv venv
source venv/bin/activate                     # Windows: .\venv\Scripts\Activate.ps1
pip install torch==2.3.0 --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cp .env.example .env                         # the defaults work: Ollama with phi4-mini
python -m uvicorn api.main:app --port 8000

cd codeautopsy-web                           # in a second terminal
npm ci
npm run dev                                  # http://localhost:5173
```

Or, with Ollama on the host: `docker compose up --build`, then <http://localhost>.

The first analysis and the first question download about 90 MB and 570 MB of models.

## Another model

Settings are in `codeautopsy/.env`; restart the backend after a change. Only the configured model is asked. If it fails, the app says so and tries no other.

| | Settings | Where your code goes |
|---|---|---|
| Local (default) | `LLM_PROVIDER=ollama`, `OLLAMA_MODEL=phi4-mini` | nowhere |
| Gemini (optional) | `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=<your key>` | your question and the code found for it go to Google |

On the 45 questions above, `gemini-3.5-flash-lite` got 40 right in a [separate benchmark](project-records/evaluation/GEMINI_MODEL_BENCHMARK.md). On Gemini's free tier, Google may use what you send to improve its products, so do not use it for confidential code. Keep keys in `.env`, which Git ignores.

## Tests

```bash
codeautopsy/venv/bin/python -m pytest        # Windows: codeautopsy\venv\Scripts\python.exe
```

1,501 backend tests passed on 2026-12-26 on Windows. Browser checks are described in the [development guide](docs/DEVELOPMENT_GUIDE.md). All documents: [docs](docs/README.md).

## Limits

- Answers can be wrong, also without a warning. Functions with the same name in different files can get mixed up.
- Nothing is executed, so behaviour that depends on configuration or data is not seen.
- Without a `GITHUB_TOKEN`, GitHub allows 60 requests an hour.
- One process, no accounts, no limit on parallel work.

## Licence

*Not chosen yet. Without one, others may read the code but not reuse it.*
