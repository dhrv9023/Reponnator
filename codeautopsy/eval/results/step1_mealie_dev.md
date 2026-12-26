# Retrieval benchmark: mealie @ 43922816a2b8, split dev

Dataset mealie-3.33.0-v1, 8725 chunks, evaluated 2026-12-20T14:45:58+00:00.

| Configuration | recall@5 | recall@10 | precision@5 | mrr@10 | ndcg@5 | median ms | p95 ms |
|---|---|---|---|---|---|---|---|
| A_semantic | 0.446 | 0.620 | 0.148 | 0.401 | 0.382 | 17.7 | 21.1 |
| B_bm25_old | 0.239 | 0.283 | 0.087 | 0.288 | 0.183 | 10.3 | 17.3 |
| B_bm25 | 0.370 | 0.500 | 0.113 | 0.307 | 0.305 | 11.5 | 17.7 |
| B_bm25_w0.5 | 0.391 | 0.435 | 0.122 | 0.333 | 0.333 | 18.1 | 27.8 |
| B_bm25_w1 | 0.348 | 0.413 | 0.113 | 0.333 | 0.328 | 18.1 | 26.2 |
| B_bm25_w2 | 0.348 | 0.370 | 0.113 | 0.313 | 0.317 | 18.0 | 24.6 |
| C_rrf_old | 0.380 | 0.467 | 0.130 | 0.411 | 0.314 | 34.6 | 45.1 |
| C_rrf | 0.467 | 0.576 | 0.157 | 0.432 | 0.419 | 35.8 | 45.1 |
| default_old | 0.402 | 0.489 | 0.130 | 0.411 | 0.330 | 32.8 | 40.1 |
| default | 0.467 | 0.576 | 0.157 | 0.462 | 0.446 | 35.1 | 44.9 |
| default_w1 | 0.457 | 0.576 | 0.148 | 0.438 | 0.430 | 43.3 | 54.0 |
| D_rrf_rerank | 0.402 | 0.591 | 0.139 | 0.433 | 0.365 | 766.4 | 963.8 |
| P_rrf_rerank | 0.402 | 0.591 | 0.139 | 0.433 | 0.365 | 781.3 | 914.5 |

## recall@5 by category

| Category | A_semantic | B_bm25_old | B_bm25 | C_rrf_old | C_rrf | default | P_rrf_rerank | D_rrf_rerank |
|---|---|---|---|---|---|---|---|---|
| api_routing | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| architecture | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| configuration | 0.50 | 0.50 | 0.00 | 0.25 | 0.50 | 0.25 | 0.50 | 0.50 |
| cross_file | 0.12 | 0.00 | 0.00 | 0.12 | 0.12 | 0.12 | 0.12 | 0.12 |
| database | 0.75 | 0.25 | 0.50 | 0.75 | 0.75 | 0.75 | 0.50 | 0.50 |
| error_handling | 0.75 | 0.50 | 0.75 | 0.75 | 0.75 | 0.75 | 0.50 | 0.50 |
| exact_symbol | 0.50 | 0.50 | 0.67 | 0.33 | 0.67 | 0.83 | 0.83 | 0.83 |
| external_integration | 0.50 | 0.00 | 0.50 | 0.50 | 0.50 | 0.50 | 0.00 | 0.00 |
| function_behavior | 0.50 | 0.17 | 0.17 | 0.50 | 0.50 | 0.50 | 0.33 | 0.33 |
| partial_identifier | 0.67 | 0.33 | 0.83 | 0.50 | 0.67 | 0.67 | 0.83 | 0.83 |

## mrr@10 by category

| Category | A_semantic | B_bm25_old | B_bm25 | C_rrf_old | C_rrf | default | P_rrf_rerank | D_rrf_rerank |
|---|---|---|---|---|---|---|---|---|
| api_routing | 0.08 | 0.00 | 0.00 | 0.00 | 0.05 | 0.00 | 0.00 | 0.00 |
| architecture | 0.06 | 0.00 | 0.06 | 0.00 | 0.00 | 0.00 | 0.13 | 0.13 |
| configuration | 0.25 | 0.67 | 0.10 | 0.50 | 0.25 | 0.17 | 0.17 | 0.17 |
| cross_file | 0.25 | 0.00 | 0.00 | 0.10 | 0.12 | 0.10 | 0.18 | 0.18 |
| database | 0.75 | 0.50 | 0.25 | 0.67 | 0.62 | 0.62 | 0.56 | 0.56 |
| error_handling | 1.00 | 0.50 | 0.67 | 1.00 | 1.00 | 1.00 | 0.57 | 0.57 |
| exact_symbol | 0.50 | 0.33 | 1.00 | 0.33 | 0.50 | 1.00 | 0.83 | 0.83 |
| external_integration | 0.10 | 0.05 | 0.25 | 0.17 | 0.50 | 0.50 | 0.00 | 0.00 |
| function_behavior | 0.50 | 0.33 | 0.08 | 0.67 | 0.50 | 0.33 | 0.42 | 0.42 |
| partial_identifier | 0.42 | 0.40 | 0.39 | 0.53 | 0.61 | 0.61 | 1.00 | 1.00 |

## Paired differences (bootstrap 95% interval, exploratory)

| Pair | metric | difference | interval | better/worse/same |
|---|---|---|---|---|
| C_rrf - A_semantic | recall@5 | +0.022 | [-0.043, +0.087] | 2/1/20 |
| C_rrf - A_semantic | mrr@10 | +0.031 | [-0.043, +0.125] | 3/4/16 |
| C_rrf - A_semantic | ndcg@5 | +0.037 | [-0.010, +0.100] | 6/2/15 |
| C_rrf - B_bm25 | recall@5 | +0.098 | [-0.033, +0.250] | 5/2/16 |
| C_rrf - B_bm25 | mrr@10 | +0.125 | [-0.041, +0.282] | 10/4/9 |
| C_rrf - B_bm25 | ndcg@5 | +0.114 | [-0.026, +0.251] | 10/3/10 |
| D_rrf_rerank - C_rrf | recall@5 | -0.065 | [-0.196, +0.043] | 2/4/17 |
| D_rrf_rerank - C_rrf | mrr@10 | +0.001 | [-0.187, +0.187] | 8/7/8 |
| D_rrf_rerank - C_rrf | ndcg@5 | -0.054 | [-0.225, +0.110] | 5/6/12 |
| B_bm25 - B_bm25_old | recall@5 | +0.130 | [-0.043, +0.304] | 6/3/14 |
| B_bm25 - B_bm25_old | mrr@10 | +0.019 | [-0.175, +0.210] | 9/5/9 |
| B_bm25 - B_bm25_old | ndcg@5 | +0.122 | [-0.027, +0.269] | 9/4/10 |
| C_rrf - C_rrf_old | recall@5 | +0.087 | [+0.000, +0.196] | 3/0/20 |
| C_rrf - C_rrf_old | mrr@10 | +0.021 | [-0.130, +0.175] | 7/4/12 |
| C_rrf - C_rrf_old | ndcg@5 | +0.105 | [-0.013, +0.233] | 8/3/12 |
| default - default_old | recall@5 | +0.065 | [+0.000, +0.174] | 2/0/21 |
| default - default_old | mrr@10 | +0.051 | [-0.083, +0.196] | 5/3/15 |
| default - default_old | ndcg@5 | +0.116 | [+0.007, +0.236] | 7/2/14 |
| default - C_rrf | recall@5 | +0.000 | [-0.065, +0.065] | 1/1/21 |
| default - C_rrf | mrr@10 | +0.030 | [-0.061, +0.148] | 2/4/17 |
| default - C_rrf | ndcg@5 | +0.027 | [-0.044, +0.122] | 2/3/18 |
| default - A_semantic | recall@5 | +0.022 | [-0.065, +0.109] | 3/2/18 |
| default - A_semantic | mrr@10 | +0.060 | [-0.062, +0.205] | 5/6/12 |
| default - A_semantic | ndcg@5 | +0.063 | [-0.025, +0.172] | 7/4/12 |
| B_bm25_w1 - B_bm25 | recall@5 | -0.022 | [-0.130, +0.065] | 1/1/21 |
| B_bm25_w1 - B_bm25 | mrr@10 | +0.026 | [-0.046, +0.113] | 3/5/15 |
| B_bm25_w1 - B_bm25 | ndcg@5 | +0.023 | [-0.055, +0.092] | 5/1/17 |
| default_w1 - default | recall@5 | -0.011 | [-0.076, +0.054] | 1/2/20 |
| default_w1 - default | mrr@10 | -0.023 | [-0.085, +0.028] | 2/4/17 |
| default_w1 - default | ndcg@5 | -0.016 | [-0.074, +0.036] | 4/3/16 |

## Candidate coverage (referenced evidence present anywhere in the candidates)

| Source | refs covered | of |
|---|---|---|
| semantic | 25 | 44 |
| name_lookup | 2 | 44 |
| bm25_old | 10 | 44 |
| union_old | 27 | 44 |
| bm25_new | 18 | 44 |
| union_new | 28 | 44 |

## Why referenced evidence misses the top 5

| Configuration | found | candidate_generation | ranking | reranking | not_in_top10 |
|---|---|---|---|---|---|
| A_semantic | 17 | 0 | 7 | 0 | 20 |
| B_bm25_old | 9 | 0 | 1 | 0 | 34 |
| B_bm25 | 13 | 0 | 5 | 0 | 26 |
| C_rrf_old | 14 | 17 | 13 | 0 | 0 |
| C_rrf | 18 | 16 | 10 | 0 | 0 |
| default | 18 | 16 | 10 | 0 | 0 |
| P_rrf_rerank | 16 | 16 | 0 | 12 | 0 |
| D_rrf_rerank | 16 | 16 | 0 | 12 | 0 |
