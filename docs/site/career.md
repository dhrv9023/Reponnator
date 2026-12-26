# Resume and interviews

How to use this project for **AI engineering** and **AI infrastructure** roles: what to write, what to say, what to learn, and what to build next.

## Does it fit the role?

**AI engineering: yes, strongly. AI infrastructure: partly.** Lead with it for the first, and pair it with the serving project below for the second.

| A role looks for | What this project shows | What is missing |
|---|---|---|
| **AI engineer:** RAG, evaluation, prompts, guardrails | All of it, with measurements | A larger test, graded by people |
| **AI infrastructure:** serving, GPUs, load, monitoring, deployment | A local model, caches, background jobs, Docker, time per step | Many users at once, load tests, a metrics dashboard, CI/CD, cloud |

Why it stands out: many RAG projects are a chatbot over PDFs. This one cuts code by its real structure, cites exact lines, and **measures how often it is right**.

## Text for the resume

### For AI engineer roles

> **CodeAutopsy: question answering over GitHub repositories** | Python, FastAPI, React, TypeScript, ChromaDB, Ollama
>
> - Built a local RAG system over GitHub repositories (AI-assisted development): syntax-aware chunking, vector + BM25 search with rank fusion, and answers cited to file and line
> - Evaluated on 45 held-out questions: 30 fully correct with a local 3.8B model, 40 with a cloud model; found that 14 of 18 development failures came from the model misreading code, not from retrieval
> - Tested reranking, HyDE and MMR, and switched them off when they showed no reliable gain

### For AI infrastructure roles

> **CodeAutopsy: local LLM application** | Python, FastAPI, Ollama, SQLite, ChromaDB, Docker
>
> - Ran a 4-bit 3.8B model on a 4 GB GPU with partial CPU offload: 6.9 s median and 19.9 s p95 per answer, with latency broken down by search, model and guard
> - Built incremental indexing with content hashing and an embedding cache, so unchanged files are not embedded again
> - Handled model failures with timeouts, limited retries for cloud calls, cancellation and a search-only fallback; packaged with Docker Compose and health checks

### One line for a profile or a repository description

> Ask questions about any public GitHub repository and get answers with the exact file and lines. Runs locally: hybrid search, a 3.8B model, and a measured evaluation.

### Words to avoid

"Production-ready", "eliminates hallucinations", "trained a model", "AI agent". None of them is true here, and one question would show it.

## Four stories to tell

Tell each one in this order: **situation, what I did, result, what I learned.** One minute each.

**1. The search was innocent.** *For "a hard problem" or "how do you debug AI?"*
Answers were wrong, and the search looked guilty. We traced 92 questions through every step. In 14 of 18 failures the right code was already in front of the model, which misread it. A better local model brought more right answers than all changes to search and prompt together. *Learned:* locate the failure before you fix anything.

**2. The reranker that stayed off.** *For "a decision based on data"*
Everybody recommends a reranker. It was built and measured: Recall@5 of 0.529 instead of 0.471, but 825 ms instead of 65 ms, on 17 questions. The gain could be chance and the cost was certain. *Learned:* a popular technique still has to earn its place.

**3. All tests green, no code read.** *For "a bug you missed"*
On Linux the parser read no code at all, although every test passed. Its time limit used a signal that works only in the main thread. Tests run there, the server does not. *Learned:* test in the environment where it will run.

**4. 0 of 234.** *For "how do you test?"*
The extractor for HTTP calls passed all its own examples, and then found 0 of 234 calls in a real project. A file there was called `requests.py`, like the library. A plain text search exposed it. *Learned:* check with a method that does not share your assumptions.

## Questions for an AI engineer

Say your answer aloud first, then open it.

1. **Why hybrid search and not only embeddings?** Embeddings find meaning, such as "log in" for `authenticate`. BM25 finds rare exact names, such as `URLSafeSerializer`. Developers ask in both ways.
2. **How are the two result lists merged?** With reciprocal rank fusion: each list gives weight / (60 + rank), and the points are added. Ranks can be compared, raw scores cannot. The weights depend on the kind of question.
3. **How do you choose chunk size?** Here the syntax tree decides: one function or method per chunk. The target is 200 tokens, because the embedding model reads at most 256. Long functions are split with 40 tokens of overlap.
4. **How do you evaluate a RAG system?** In layers. Search: is the deciding code in the first k results? Context: did it reach the prompt? Answer: right, partly or wrong? The layers show where a failure arises.
5. **What are recall@k and MRR?** Recall@k is the share of the needed results among the first k. MRR is the average of 1 / place of the first right result. Recall asks "is it there?", MRR asks "how high?".
6. **How certain is 30 of 45?** Not very. It is 67 %, and a 95 % interval runs from about 52 % to 79 %. The questions and the grading also came from an AI assistant. It is an indication.
7. **Why keep held-out questions?** Success on development questions looked much better: 87 of 92, against 30 of 45 on new repositories. Whatever you tune on stops being a test.
8. **How do you reduce hallucinations?** Limit the model to the code found, allow it to say "not shown", compare names and numbers with the code, check sentences with an entailment model, and always show sources. That reduces the problem and does not end it.
9. **How reliable is the guard?** Good for invented names and numbers, weak for whole sentences. In 652 answers it replaced 23, and 10 of those had been right. Now it mostly warns instead of refusing.
10. **How do you handle prompt injection?** The prompt says that code is data. More important: the model has no tools and no other data, so the worst case is a misleading answer. Limiting the damage is safer than trusting an instruction.
11. **Why not fine-tune?** The model lacked knowledge of one particular repository, and that changes with every commit. RAG fits that. Fine-tuning could help with *reading code better*, but needs good training data.
12. **Why no agent?** A fixed sequence is repeatable, faster and easy to test. An agent would make sense if a question needs several searches that depend on each other.
13. **Why not put the whole repository into a long context?** It does not fit a small local model, costs more time or money for every question, and does not tell the reader where an answer came from.
14. **What would you improve first?** The evaluation: more questions, written and graded by people. Then a stronger model, because that is the measured limit.

## Questions for AI infrastructure

These start from the project and go beyond it. Where the project does not do something, say so.

1. **How much GPU memory does a model need?** Weights + KV cache + working memory. For `phi4-mini`: 3.8 billion numbers at 4 bits are about 2.5 GB in practice. The cache for 8,192 tokens is about 1 GB. With working memory, 4.2 GB were measured, which is why it did not fit a 4 GB card.
2. **What is the KV cache?** For each earlier token the model keeps the keys and values of attention, so it does not compute them again. It grows with context length and with the number of requests at once. Per token: 2 × layers × KV heads × head size × bytes per number.
3. **What is continuous batching?** Requests join and leave the running batch after every token, instead of waiting until the whole batch is finished. The GPU stays busy, and throughput rises strongly.
4. **Latency or throughput?** Latency is the wait of one user, throughput the work per second for all. Bigger batches help throughput and can hurt latency. Choose the target first.
5. **What do TTFT and TPOT mean?** Time to first token: waiting in the queue and reading the prompt. Time per output token: the speed of writing. For a chat, TTFT decides how fast it feels.
6. **What does quantization cost?** Less memory and often more speed, for some loss of quality. The loss has to be measured on your own task, because general benchmarks can hide it.
7. **Ollama or vLLM?** Ollama is easy and good for one user on a laptop. vLLM is made for many requests at once, with continuous batching and paged memory for the KV cache. For a server I would test vLLM first.
8. **How many users could this project serve?** It was built for one. At 6.9 s per answer, one at a time, that is roughly 500 answers an hour at best. A simple rule helps: requests in progress = arrivals per second × seconds per request.
9. **How would you scale it?** Move the model to its own server with batching, put jobs into a real queue with separate workers, use a shared database and vector store, add login and limits. The API itself is the easy part.
10. **What would you monitor?** TTFT, time per token, p95 and p99, queue length, GPU memory, KV cache use, error rate, cost per request. And quality: a small fixed test set, run after each change.
11. **Why p95 and not the average?** An average hides the slow ones. Here the median is 6.9 s, and one answer in twenty takes about 20 s, because half of the model ran on the processor.
12. **How do you handle a failing model server?** Time limits, a few repeats with growing waits only for temporary errors, a limit on requests, and a useful fallback. Here the user then gets the search results without an answer, and never silently another company's model.
13. **What did you cache, and what can go wrong?** Embeddings by content hash, and answers by question, model, index and version. The model was once missing from the key, so one model's answer could appear as another's. A cache key must contain everything that changes the result.
14. **How do you release a new model safely?** Run the fixed test set, send a small share of traffic to it, compare quality, latency and cost, and keep the old one ready.

## Words you must be able to explain

| Word | In one line |
|---|---|
| Prefill, decode | Reading the prompt at once, then writing one token at a time |
| Prefix caching | Reusing the work for a shared beginning, such as the same system prompt |
| Speculative decoding | A small model proposes tokens, the large one checks several at once |
| Tensor parallelism | One layer is split over several GPUs |
| Paged attention | KV cache in small blocks, so less memory is wasted |
| INT4, INT8, FP16 | Bits per number: 4, 8 or 16 |
| Approximate search (HNSW) | Fast vector search that may miss the best hit; here exact up to 20,000 chunks |
| Cross-encoder | Reads question and text together; better order, much slower |
| Drift | Quality changes because questions, data or the model changed |
| SLO | A promise you measure, such as "95 % of first tokens within 1 s" |

## The next project: an LLM serving benchmark

This closes the infrastructure gap. Do most of it yourself, so that you have a clear answer to "what did you build on your own?". Keep CodeAutopsy as it is.

**The question it answers:** *how many users can one GPU serve, at what speed and what price?*

| Step | Do | Finished when |
|---|---|---|
| 1 | Serve one small model with Ollama and with vLLM on the same rented GPU. Use the same model at the same precision, or say clearly what differs | Both answer the same request |
| 2 | Write a load test with 1, 8 and 32 users | It records TTFT, tokens per second, p50, p95 and errors |
| 3 | Change one thing at a time: precision, context length, batch limit | A table with one row per run |
| 4 | Add Prometheus and Grafana | One screenshot shows the moment it gets overloaded |
| 5 | Package it: Docker, a CI pipeline, a small Kubernetes deployment | One command starts everything |
| 6 | Calculate the cost of 1,000 requests | GPU price per hour / requests per hour × 1,000 |
| 7 | Write one page: numbers, one surprise, your recommendation | A stranger can repeat it |

Set a spending limit and switch the GPU off after each session. **Write the resume line only after you have the numbers:**

> Benchmarked [model] on [GPU] with vLLM and Ollama at up to 32 concurrent users; [X] tokens/s, p95 of [Y] s, $[Z] per 1,000 requests

## The hard questions about you

**"Did you write this yourself?"**
"I built it with an AI assistant, which wrote much of the code. I set the goals, made the decisions and tested it. Pick any part, and I'll explain why it is like that." Then be able to do it.

**"What is weak about it?"**
"The local model is fully right in only 30 of 45 cases, the test is small and was graded by an AI, and it serves one user." Say it calmly. Knowing the limits is a strength.

**"What did you do without AI?"**
Make this true before the interview: change one thing yourself, or grade the 45 answers yourself and write down where you disagree.

## Checklist before you apply

1. Read "Explain it" and pass its self-test without looking.
2. Know three parts deeply: hybrid search, the evaluation, and why answers go wrong.
3. Draw the pipeline from memory in two minutes.
4. Record a two-minute video of the app and put it at the top of the README.
5. Make one change yourself, without AI.
6. Grade the 45 answers yourself.
7. Look through the public repository as a stranger would: no keys, no private files, nothing about others that should stay private.

## A plan for four weeks

| Week | Goal |
|---|---|
| 1 | Understand this project: "Explain it", then sections [4](#s4), [5](#s5) and [13](#s13). Record the video |
| 2 | Answer all 28 questions on this page aloud. Make your own change |
| 3 | Serving benchmark, steps 1 to 3 |
| 4 | Steps 4 to 7, update the resume, two practice interviews |
