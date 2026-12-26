# Technology stack and reasons

| Technology | Used for | Reason (and caveat) |
|---|---|---|
| Tree-sitter | AST parsing, 8 grammars | Error-tolerant, multi-language; needs per-language queries; unsupported languages fall back to regex |
| NetworkX | In-memory call graph, PageRank, BFS | Neighbour lookup is an adjacency problem; one load instead of per-hop vector-DB queries. |
| sentence-transformers (MiniLM) | local embeddings | no API cost |
| ChromaDB | vector store | local, no infrastructure |
| rank-bm25 | keyword retrieval | exact identifier matches |
| LangGraph | traversal agent | explicit state machine (agent output currently unused downstream) |
| Ollama, `phi4-mini` | LLM (default) | questions and code stay on the machine; best local model tested |
| Gemini, Groq | LLM (optional) | more right answers with Gemini in one benchmark; code leaves the machine, so the app asks first. Groq also serves the help chat |
| FastAPI + aiosqlite | API + durable job state | typed async API; jobs persist in `data/jobs.db` |
| React 18, Vite, Tailwind | frontend | no router or highlighter library: the Academy uses the existing `?view=` scheme and a small in-repo tokenizer to avoid new dependencies |
| Pydantic v2 | API models; RepoBlueprint and snapshot schema | already a dependency; rejects unknown fields and invalid values when an object is built |
| PyYAML | Compose, GitHub Actions and Kubernetes files | node tree only (`yaml.compose`), never object construction |
| pytest | tests | `pytest.ini` at repo root |
