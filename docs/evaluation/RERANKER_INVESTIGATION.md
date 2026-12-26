# Reranker scoring: contract, repair and measurements

Status: **ranking defect fixed 2026-12-20; confidence remains uncalibrated.** Found 2026-12-19 on top of `6facc89`.

**Since the Phase 5.5 benchmark, reranking and MMR are off by default** ([RETRIEVAL_BENCHMARK.md](RETRIEVAL_BENCHMARK.md)). The contract below applies when `RERANK_ENABLED=true`.

## Scoring contract

| Question | Answer |
|---|---|
| Model | `cross-encoder/ms-marco-MiniLM-L-6-v2`, one label, `Identity` activation (sentence-transformers 2.7.0) |
| What it returns | one raw logit per (query, first 512 characters of chunk) pair; unbounded, often negative |
| Direction | higher is better, declared as `score_direction` on the model; an undeclared model is not used |
| Calibrated | no. Not a probability, not comparable across queries in any verified way |
| Every input scored | required. Otherwise the whole batch is rejected |
| Ties | keep the fusion order |
| Missing, NaN, infinite, wrong count, exception, timeout (`RERANK_TIMEOUT_SECONDS`, 30) | fusion order for every candidate; `ranking_method = "fusion:reranker_failed"` |
| Original rank kept in | `source_ranks` (per signal), `fusion_rank`, `fusion_score` |
| RRF | `sum(weight / (60 + rank))`, entity matches `+0.9`, top 30 go to the reranker, which then decides the order |
| Confidence | does not read any retrieval score; see below |

Pipeline: semantic + BM25 + HyDE + entity lookup → RRF → cross-encoder → query-type filter → MMR → graph expansion → context → answer → faithfulness guard → citations and confidence. Code: `codeautopsy/rag/reranking.py`, `rag/hybrid_retriever.py`, `rag/response_formatter.py`.

`combined_score` is an ordering key in (0, 1] made from the final reranked position, so multiplicative penalties and sorts work whatever the model's range. `rerank_score` keeps the raw logit. MMR alone uses a within-pool min-max of the logits, which preserves order and ignores sign and offset.

## Confidence

`medium`: the answer expresses no doubt or hedging and cites retrieved code. Otherwise `low`. `high` is never returned. Neither level says the retrieved code is relevant or the answer correct. The API type is unchanged, and cached answers are keyed `query:v2` so old ones are not served.

## Measurements (real model, offline)

`python -m eval.rerank_eval [--probe] [--baseline <old hybrid_retriever.py>]` over the pinned itsdangerous snapshot (200 chunks). The baseline is `git show 6facc89:codeautopsy/rag/hybrid_retriever.py`. HyDE and query expansion are off (no LLM). Full output: `codeautopsy/eval/results/rerank_eval*.json`.

Golden set, **5 questions**:

| Variant | Recall@5 | Recall@10 | MRR@10 | nDCG@5 | P@5 | median ms |
|---|---|---|---|---|---|---|
| repaired, reranker on | 0.42 | 0.62 | 0.53 | 0.39 | 0.28 | 732 |
| repaired, reranker off | 0.60 | 0.67 | 0.80 | 0.61 | 0.32 | 23 |
| repaired, reranker on, MMR off | 0.67 | 0.67 | 0.50 | 0.49 | 0.36 | 729 |
| before, reranker on | 0.62 | 0.67 | 0.51 | 0.47 | 0.32 | 727 |
| before, reranker off | 0.38 | 0.52 | 0.80 | 0.47 | 0.16 | 23 |

Docstring known-item probe, 20 queries (lexically easy and saturated):

| Variant | Recall@5 | MRR@10 | nDCG@5 |
|---|---|---|---|
| repaired, reranker on | 1.00 | 1.00 | 0.996 |
| repaired, reranker off | 0.975 | 0.93 | 0.92 |
| before, reranker on | 1.00 | 1.00 | 1.00 |
| before, reranker off | 0.875 | 0.88 | 0.85 |

Order was identical across 3 runs of each golden question. Binary relevance only.

**On the golden set the repaired reranker path scores below both the old one and reranker-off.** No pool in either question set was all-negative, so the defect never fired there; the difference is the diversity step. Dividing by a positive maximum stretched logit gaps so far that MMR rarely acted; on a [0, 1] scale it does. With MMR off Recall@5 is highest but MRR is not. Five questions cannot settle `lambda` or whether to keep MMR, so neither was changed. Reranker-off improved over before because fusion order now gives MMR position-based relevance; previously the +0.9 entity boost squashed every other normalised RRF score towards 0, so diversity dominated.

Where the defect does fire (real model, paraphrased questions whose 30 candidates all score below zero, first result):

| Question | Before | After |
|---|---|---|
| what stops someone from tampering with a cookie? | `docs/conf.py` (-11.48) | `BadSignature.__init__` (-10.21) |
| how does base64 padding get stripped? | `docs/conf.py` (-11.49) | `base64_decode` (-4.98) |
| how is JSON compressed before signing? | `load_payload` (-11.44) | `dump_payload` (-1.59) |
| what happens when a token is too old? | `docs/conf.py` (-11.43) | `TimedSerializer.loads` (-9.58) |

Five of six such questions tried were all-negative. These are observations, not a labelled benchmark.

## Remaining limitations

* Confidence is uncalibrated. Calibrating needs labelled (question, chunk) pairs with a held-out split.
* MMR's bag-of-words penalty is strong on code; `lambda` = 0.7 is unmeasured on an adequate set.
* The reranker sees only the first 512 characters of a chunk.
* BM25 hits with score 0 still receive RRF credit.
* The entity boost does not survive reranking (as before).
* A timed-out prediction cannot be killed; while it runs, requests use the fusion order.
* Measured on one small Python library.

## The defect as found (2026-12-19)

### Root cause
One field, `combined_score`, holds four different quantities with incompatible scales, and later steps assume it is a non-negative number in `[0, 1]`.

| Stage | Function | What it writes | Problem |
|---|---|---|---|
| Fusion | `rag/hybrid_retriever.py` `HybridRetriever.retrieve` (RRF) | about 0.01 to 0.02; entity hits add 0.9 | A rank score, not a relevance score |
| Rerank | `HybridRetriever._cross_encode` | raw logit, replacing RRF and the entity boost | Unbounded, often negative |
| Filter | `rag/retriever.py` `Retriever._apply_filters` | `score *= 0.8` for entry points | On a negative score this **raises** it |
| Select | `HybridRetriever._mmr_select` | `score / max(score)`, only when `len(pool) > k` | A negative maximum **reverses the order** |
| Graph | `Retriever.retrieve_by_graph` | `score * 0.7` | Same sign problem as the filter |
| Confidence | `rag/response_formatter.py` `format`, `_calculate_avg_score`, `_assess_confidence` | averages the field, compares with 0.75 and 0.50 | Meaning depends on which path ran |

`rag/context_builder.py` also orders chunks by this field.

### Synthetic test cases (current behaviour)
Input pool in descending order, `k` results requested. Produced by calling the current functions directly.

| # | Case | Input scores | Output (score) | Confidence | Should be |
|---|---|---|---|---|---|
| T1 | all negative, pool > k=2 | best -2, mid -8, worst -11 | **worst 5.5, mid 4.0; best is dropped** | **high** | best, mid; low |
| T2 | all negative, pool <= k | best -0.5, mid -2 | best, mid unchanged | low | order correct; confidence from calibrated relevance |
| T3 | mixed, k=2 | 6, -3, -9 | best 1.0, mid -0.5 | low | the strong hit should not be averaged away |
| T4 | tiny positive maximum, k=2 | 0.01, -9, -10 | best 1.0, mid **-900** | low | no division by a near-zero maximum |
| T5 | maximum exactly 0 | 0, -1, -5 | best 0, mid -1 (guard `or 1.0`) | low | order correct by luck of the guard |
| T6 | WHERE_IS, entry-point penalty | impl -4.0, entry -4.5 | **entry -3.6 above impl** | low | penalty must lower the entry point |
| T7 | reranker off or missing, pool <= k | RRF 0.016, 0.010 | unchanged | **low for any question** | not derived from RRF |
| T8 | reranker off, pool > k | same RRF | 1.0, 0.64 | **high for any question** | not derived from RRF |
| T9 | reranker off, entity boost | 0.911, 0.0105 | 1.0, 0.012 | medium | boost is fine for ranking, not for confidence |

"Reranker off" and "reranker output missing" behave the same: `_cross_encode` returns the RRF pool unchanged when the model cannot be loaded or `predict` raises.
