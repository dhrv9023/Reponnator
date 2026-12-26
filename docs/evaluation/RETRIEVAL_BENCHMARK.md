# Retrieval benchmark and ranking decision (Phase 5.5)

> Measured before the identifier-aware BM25 tokenizer. See [IDENTIFIER_RETRIEVAL.md](IDENTIFIER_RETRIEVAL.md).

Run 2026-12-20 on one Windows laptop, CPU only, offline. No LLM was called.

## Decision

| Setting | Before | Now | Why |
|---|---|---|---|
| Cross-encoder reranking | on | **off** (`RERANK_ENABLED=true` to opt in) | missed the bar set before the held-out run; adds about 0.7 s |
| MMR diversity selection | `lambda` 0.7 | **none** (`MMR_LAMBDA=1.0`) | no held-out gain with or without the reranker |
| Keyword hits sharing no token with the query | given RRF credit | **dropped** | they are not hits; no metric changed |
| Reranker input window | 512 characters | unchanged | full text showed no reliable gain and is 1.7 times slower |

The evidence for turning reranking off is **not** evidence that reranking is useless. Its held-out point estimates are higher than the new default's. They are not reliable enough, on 17 questions, to justify ten times the latency under the rule chosen in advance. Keep it as an experimental option and re-test with more labels.

## Repository

| | |
|---|---|
| Repository | https://github.com/langchain-ai/langchain, `libs/community` |
| Tag / commit | `langchain-community==0.2.5` / `79a64207f59065e7b99974b22fb4cb7c26fe2204` |
| Tree / `libs/community` tree | `7e692708b295040d0662ae92d534f5550c260778` / `d01f5e59fb0637fb8583476650007680d327b723` |
| Files indexed / chunks | 1,156 / 17,912 |
| Parser / chunker | source hashes `8299dd1d5c16` / `4930482523d6` (neither has a version number) |
| Chunking | 200 tokens, 40 overlap, minimum 10 |
| Embedding model | `all-MiniLM-L6-v2`, revision `1110a243` |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2`, cached revision recorded in each result file |

The source files are identical to the installed `langchain_community` 0.2.5 wheel. The checkout was read and parsed, never executed. Indexing took 78 s to parse and 19 minutes to chunk and embed.

## Dataset

`codeautopsy/eval/datasets/langchain_community.json`, version `lc-0.2.5-v1`: 40 questions, five each of exact lookup, cross-file, behaviour, data transformation, error handling, configuration, external integration and unanswerable. 20 are development and 20 held-out, alternating within each category, so there are 18 and 17 answerable questions.

* **Labels** are source references: file, symbol, anchor text, line, line hash, grade (2 answers, 1 supports). Chunk ids are resolved at run time, so re-chunking does not invalidate them. The harness refuses to run if an anchor no longer matches its line.
* **Method:** written from source inspection before any retrieval was run on this repository.
* **Self-reviewed.** The same AI assistant wrote the questions, the labels and this report, and knows how the retriever works. No second person has checked any label. This is the largest weakness of the benchmark.
* Reference lists are what the labeller identified, not proven complete. A retrieved chunk that answers a question but is not listed counts as a miss.
* `pyproject.toml` produced no chunk. That label is marked `not_indexed` and counts as a miss in every configuration.

## Method

`codeautopsy/eval/retrieval_benchmark.py`. Candidates: semantic top 15 and BM25 top 10 fused by RRF (k = 60), reranking pool at most 30, top 10 returned. Query expansion and HyDE are off. Configurations A to E have the exact-name entity lookup off; the `P_` and `default` rows have it on, as the application does.

Recall@k is the share of references found (each counted once, however many chunks hit it). Precision@5 is the share of the top 5 chunks matching any reference. nDCG@5 uses gain `2^grade - 1`. Low precision is expected: most questions have one or two references.

The configuration and the decision rules were written to `eval/results/retrieval_lc_preregistration.json` before the held-out run, which was run once.

## Results

### Held-out (17 answerable)

| Configuration | Recall@5 | Recall@10 | P@5 | MRR@10 | nDCG@5 | median ms | p95 ms |
|---|---|---|---|---|---|---|---|
| A semantic only | 0.471 | 0.676 | 0.106 | 0.374 | 0.376 | 16 | 17 |
| B BM25 only | 0.147 | 0.206 | 0.035 | 0.091 | 0.103 | 26 | 42 |
| C hybrid RRF | 0.471 | 0.588 | 0.106 | 0.254 | 0.295 | 61 | 76 |
| D RRF + reranker | 0.588 | 0.647 | 0.118 | 0.303 | 0.361 | 761 | 857 |
| E RRF + reranker + MMR 0.7 (old default path, entity off) | 0.529 | 0.647 | 0.106 | 0.298 | 0.336 | 769 | 864 |
| E, MMR 0.9 (selected on development) | 0.588 | 0.706 | 0.118 | 0.326 | 0.376 | 771 | 860 |
| D with full chunk text | 0.588 | 0.647 | 0.118 | 0.335 | 0.387 | 1327 | 1580 |
| Old application default (entity, rerank, MMR 0.7) | 0.529 | 0.647 | 0.106 | 0.298 | 0.336 | 825 | 929 |
| **New application default** (entity, no rerank, no MMR) | **0.471** | **0.588** | **0.106** | **0.280** | **0.314** | **65** | **79** |

**The new default is lower than the old one on every held-out point estimate** (Recall@5 by 0.06, nDCG@5 by 0.02). That is the price of the rule below, at one thirteenth of the latency.

### Development (18 answerable)

| Configuration | Recall@5 | Recall@10 | P@5 | MRR@10 | nDCG@5 |
|---|---|---|---|---|---|
| A semantic only | 0.528 | 0.639 | 0.122 | 0.353 | 0.379 |
| B BM25 only | 0.306 | 0.417 | 0.078 | 0.214 | 0.193 |
| C hybrid RRF | 0.500 | 0.528 | 0.111 | 0.378 | 0.403 |
| D RRF + reranker | 0.694 | 0.778 | 0.156 | 0.471 | 0.478 |
| E RRF + reranker + MMR 0.7 | 0.611 | 0.778 | 0.133 | 0.476 | 0.447 |
| E, MMR 0.9 | 0.778 | 0.778 | 0.167 | 0.478 | 0.508 |
| D with full chunk text | 0.639 | 0.778 | 0.133 | 0.465 | 0.456 |
| New application default | 0.556 | 0.583 | 0.122 | 0.434 | 0.458 |

### All 35 answerable (includes the development questions, so read as exploratory)

| Configuration | Recall@5 | Recall@10 | MRR@10 | nDCG@5 |
|---|---|---|---|---|
| A semantic only | 0.500 | 0.657 | 0.364 | 0.377 |
| C hybrid RRF | 0.486 | 0.557 | 0.318 | 0.350 |
| D RRF + reranker | 0.643 | 0.714 | 0.389 | 0.422 |
| E, MMR 0.9 | 0.686 | 0.743 | 0.404 | 0.444 |

### Paired bootstrap, 95% interval (exploratory)

| Comparison | Set | Recall@5 | MRR@10 | nDCG@5 |
|---|---|---|---|---|
| E 0.9 − C | held-out | +0.118 [0.000, 0.294] | +0.073 [−0.062, 0.189] | +0.081 [−0.038, 0.202] |
| E 0.9 − D | held-out | 0.000 [0.000, 0.000] | +0.024 [−0.012, 0.061] | +0.014 [−0.015, 0.044] |
| D − C | held-out | +0.118 [0.000, 0.294] | +0.049 [−0.087, 0.168] | +0.067 [−0.051, 0.188] |
| D − C | all 35 | +0.157 [0.029, 0.300] | +0.072 [−0.063, 0.202] | +0.071 [−0.050, 0.191] |
| C − A | held-out | 0.000 [−0.176, 0.176] | −0.121 [−0.236, −0.018] | −0.081 [−0.200, 0.044] |

D against C involved no tuning, and on all 35 questions its Recall@5 interval is above zero. That is the best evidence in favour of reranking. It was not the test chosen in advance, so it did not change the decision.

## The decision rules and their outcome

1. *Reranking on only if the selected configuration beats C on held-out Recall@5 or nDCG@5 with an interval above zero, without lower MRR.* The lower bound for Recall@5 is exactly 0.000 (2 questions better, none worse). **Not met: off.**
2. *MMR kept only if it beats no-MMR with an interval above zero.* **Not met: removed.**

## Questions asked

| Question | Answer from this benchmark |
|---|---|
| Does semantic beat BM25? | Yes, clearly, except exact-identifier lookup, where BM25 did well on held-out. |
| Does hybrid RRF beat each method? | It beats BM25. It does **not** beat semantic only: equal Recall@5 held-out, and lower MRR (interval below zero). |
| Does reranking help? | Probably Recall@5 (+0.12 held-out, +0.19 development). Not shown reliably for MRR or nDCG@5. |
| Does MMR add diversity at acceptable cost? | No reliable benefit. At 0.7 it lowered Recall@5 on both splits, with and without the reranker; 0.9 looked better on development and gave nothing reliable on held-out. |
| Is 700 ms justified? | Not on this evidence. |
| Which categories gain from reranking? | Recall@5 rose in configuration, external and lookup (development), errors and configuration (held-out). |
| Which get worse? | Behaviour (development Recall@5 0.67 to 0.50; held-out MRR 0.62 to 0.29). Transformation MRR fell on both. |
| Unanswerable questions? | Every configuration still returns 10 chunks. See below. |

Categories hold two or three questions per split. They suggest where to look; they are not results.

## Unanswerable questions

Retrieval cannot abstain. The best reranker logit for the five unanswerable questions was −7.97, −7.29, −4.29, −3.62 and −1.76. For answerable questions it ranged from −6.28 to 6.30, and 10 of 35 were at or below zero. The ranges overlap, so no threshold on this score separates them. Whether the answering model abstains was not tested (no LLM calls).

## MMR investigation

On the original five itsdangerous questions, Recall@5 fell from 0.67 to 0.42 with MMR. Two displacements explain all of it:

* one question lost a relevant sub-chunk of `TimestampSigner.unsign` that was 0.89 similar to another sub-chunk of the same function, and gained a third sibling that is not labelled;
* one question with a single relevant chunk (`BadSignature`) lost it for being 0.64 similar to `BadTimeSignature`, taking that question from 1.0 to 0.

The similarity term is a bag-of-words cosine over whole chunks (median 0.13, 90th percentile 0.51 within those pools). Sub-chunks share a header and 40 tokens of overlap, and sibling classes share most of their words, so "similar text" often means "the next part of the answer". The context compressor already removes near-duplicates later in the pipeline. Min-max scaling was not the cause by itself: a weight of 0.9 reduces the effect, and 1.0 removes it.

## Zero-score BM25 hits

`_keyword_search_stemmed` returned its top 10 even when fewer chunks contained any query token, filling the list with chunks in file order, each of which then received an RRF share. It happened on one development question (8 of 10) and no held-out one; no metric changed. It is a correctness bug, now fixed. The test is token overlap, **not** `score > 0`: BM25 gives a matching term a score of 0 when it occurs in exactly half of the chunks.

## The 512-character window

64% of chunks are longer than 512 characters, 87% of function sub-chunks are, and 33% of all chunk text is never read by the reranker. Full chunks mostly fit the model: 99% are under 300 tokens, the longest is 516 and 2 of 17,912 exceed 480 (the limit is 512, shared with the query). Reading them changed Recall@5 by −0.056 on development and 0.000 on held-out, and MRR by +0.032 on held-out (interval includes zero), at 1.3 s instead of 0.76 s. No reason to change.

## Why questions are missed

From the new default's top 5 (25 missed references; `eval/results/retrieval_lc_failures.json`):

| Reason | References |
|---|---|
| in the candidate pool, ranked below 10 | 8 |
| just outside the candidate pool (rank 16 to 100 in a signal) | 8 |
| neither signal ranks it in its first 100 | 5 |
| ranked 6 to 10 | 3 |
| not indexed | 1 |

Candidate generation limits quality more than ordering does. One concrete cause: the BM25 tokenizer splits on spaces only, so `tavily` does not match `TavilySearchAPIWrapper` and `environment` does not match `os.environ[...]`. Several targets have no BM25 rank at all for this reason or because the question uses different words. **Splitting identifiers is the most promising next change.** It was not made here: it is a retrieval change that needs its own development and held-out measurement, and the held-out set has now been seen once.

Cross-file questions scored close to zero in every configuration. Per-question tables: `eval/results/retrieval_lc_per_question.md`.

## Latency and memory

| Stage (median ms) | Cost |
|---|---|
| query embedding | 14 |
| semantic search | 4 |
| BM25 | 37 to 46 |
| RRF and bookkeeping | 0.2 |
| reranker inference (30 pairs) | 700 (p95 780) |
| MMR | 9 (0 when off) |
| context building and formatting | 5 |

Cold start: index load and embedding model 13 to 17 s, reranker load under 0.1 s from a warm file cache, first inference 0.7 s. Working set: 212 MB before models, 878 MB with the index and embedding model, 1,036 MB with the reranker. These are single-machine figures, not production latency.

## Confidence is not a quality metric

The answer's `confidence` field reports whether the answer cites retrieved code without hedging. It does not measure relevance or correctness, and nothing here used it. **Recommendation:** when the UI shows it, or at the next API version, rename it to something like `citation_support` with values `cited` / `uncited`. Not changed now, to avoid breaking the API.

## Reproducing

```bash
git -c core.autocrlf=false clone --depth 1 --filter=blob:none --sparse --branch "langchain-community==0.2.5" https://github.com/langchain-ai/langchain lc
git -C lc sparse-checkout set libs/community/langchain_community
cd codeautopsy
python -m eval.retrieval_benchmark build --dataset eval/datasets/langchain_community.json --checkout ../lc --workdir /scratch/work
python -m eval.retrieval_benchmark run   --dataset eval/datasets/langchain_community.json --checkout ../lc --workdir /scratch/work --split dev --out /scratch/dev.json
```

`--checkout` and `--workdir` must be outside the project. Rankings were identical across repeats and across a new process. Result files are in `codeautopsy/eval/results/`: `retrieval_lc_{dev,heldout}` (all configurations, measured before the default changed), `*_shipped` (after). The five-question `itsdangerous` results in `rerank_eval*.json` are kept as a regression set; `rerank_eval_phase55.json` adds the new default (Recall@5 0.60, MRR 0.80, unchanged from reranker-off).

## Limitations

* 35 answerable questions, self-labelled, one repository of many similar integration wrappers.
* 17 held-out questions: one question moves Recall@5 by about 0.03 to 0.06.
* The held-out set has been used once and is now seen; the next decision needs fresh questions.
* Answer quality, abstention and graph expansion were not evaluated.
* HyDE and query expansion, which the application uses when an LLM is configured, were off.
