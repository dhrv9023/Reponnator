# Performance and reliability

Measured on 2026-12-25 on one laptop. These are single runs that show where time goes, not a benchmark.

| | |
|---|---|
| Machine | Ryzen 5 8645HS (6 cores), 15.6 GB RAM, RTX 2050 with 4 GB, Windows 11 |
| Language model | `qwen2.5:3b`, Q4_K_M, context 8,192, Ollama 0.40.25, entirely on the GPU |
| Embeddings and checking | `all-MiniLM-L6-v2` and `nli-deberta-v3-small`, on the CPU |

## Analysing a repository

Seconds, from the server's job records, starting with nothing stored.

| Repository | Commit | Files | Chunks | Download | Parse | Chunk + embed | Total |
|---|---|---|---|---|---|---|---|
| sindresorhus/p-limit (JavaScript) | `a8a6fbe` | 9 | 53 | 5.5–17.8 | 0.6 | 6.8–7.9 | 14–25 |
| miguelgrinberg/microblog (Python) | `a975ef6` | 39 | 249 | 9.3 | 1.6 | 16.3 | 27 |
| healthchecks/healthchecks (Python) | `54c16e9` | 619 | 5,498 | 64.2 | 31.3 | 342.8 | 438 |

- Embedding on the CPU dominates: about 17 chunks a second.
- Opening an analysed repository again took under 0.5 s for all stages.
- healthchecks needs 47 MB on disk, plus its share of the vector store (57 MB for four repositories).
- gorilla/mux (Go) was analysed too, but its first run was not timed by stage.

## Answering a question

Seconds. "Cold" is the first question, with the model unloaded.

| Stage | microblog, cold | microblog, warm | healthchecks, cold | healthchecks, warm |
|---|---|---|---|---|
| Understanding the question, incl. a sample text for the search | 7.4 | 0–3.0 | 7.4 | 0–5.2 |
| of which loading the model | 4.3 | 0 | 4.3 | 0 |
| Embedding the question | 0.06 | 0.01–0.07 | 0.06 | 0.02–0.09 |
| Vector search | 0.09 | 0.01 | 0.12 | 0.01 |
| Keyword search | <0.01 | <0.01 | 0.01 | 0.01 |
| Retrieval in total, incl. merging | 0.16 | 0.02–0.08 | 0.21 | 0.04–0.11 |
| Building context and prompt | <0.01 | <0.01 | <0.01 | <0.01 |
| Writing the answer | 2.6 | 2.9–6.9 | 4.0 | 2.3–4.2 |
| Checking the answer | 1.4 | 2.1–9.8 | 5.3 | 2.0–4.9 |
| **Total** | **11.8** | **8.1–19.4** | **17.7** | **6.3–14.4** |

- Once per server start and repository, preparing the models and indexes adds about 8.5 s.
- Over the 29 evaluation questions the median was 10.4 s (2.5–30.9).
- The model writes about 49 tokens a second and reads a prompt of 1,100–2,700 tokens in about 1 s.
- Answers are not streamed. The reader sees nothing before the total time has passed, so there is no time to first token to report.
- An identical first question comes from the in-memory cache at once.

**Memory.** The backend uses 1.1–1.4 GB for one repository and reached 2.1 GB after analysing a large one. The model needs 2.3 GB of GPU memory.

**First use.** The first analysis downloads about 90 MB and the first question about 570 MB of models. In the container that first question took over two minutes.

## Reliability

| Case | How tested | Result |
|---|---|---|
| Ollama not running | real server | No answer is invented. The places found are shown, with the reason (7 s) |
| Model not installed | real server | The same (8 s) |
| Model too slow | real server, 2 s limit | The same; not retried (12 s) |
| Answer cut off, empty answer | automated tests; one cut-off seen with the real model | Marked as cut off / treated as a failure |
| Nothing relevant in the code | real model | "Insufficient context", 8 of 8 in both question sets |
| Stop while the model works | browser, real model | Ends; the question stays editable; the next one works |
| Reload, other repository | browser | The conversation is kept, separately for each repository |
| Server restart | container | Analysed data is still there. An interrupted job is marked failed and can be started again |
| Six identical submissions at once | real server | **Was broken:** five were accepted and one of them failed. Now one is accepted, the others get 409 |
| Four questions at once | real server | All right, 18 s together; a health check never took over 0.03 s |
| GitHub's hourly quota used up | real server | **Was broken:** the job slept without a word, for up to an hour. Now it stops and says when to try again |
| Analysis on Linux and in Docker | container | **Was broken:** no code was read at all. Fixed; 214 chunks for itsdangerous, as on Windows |

## Final checks, 2026-12-26

| What | Result |
|---|---|
| 17 questions through the API, invented small repository, `phi4-mini` | model time 2.5 s at the median, 5.5 s at most; no failed request |
| Analysis of `microblog` / `p-retry` / `p-limit` | 37 / 20 / 12 s |
| Analysis of `itsdangerous` in Docker, with the first download of the embedding model | 54 s |
| Local answers with every outside connection blocked | work, and nothing tried to connect (the models were already on the computer) |

## Known limits

- Jobs and questions run in one process with no limit on how many run at once.
- The answer cache is lost on restart, because the optional `diskcache` package is not in `requirements.txt`.
