# Retrieval benchmark: langchain_community @ 79a64207f590, split dev

Dataset lc-0.2.5-v1, 17912 chunks, evaluated 2026-12-20T13:43:28+00:00.

| Configuration | recall@5 | recall@10 | precision@5 | mrr@10 | ndcg@5 | median ms | p95 ms |
|---|---|---|---|---|---|---|---|
| A_semantic | 0.528 | 0.639 | 0.122 | 0.353 | 0.379 | 16.3 | 21.4 |
| B_bm25 | 0.306 | 0.417 | 0.078 | 0.214 | 0.193 | 29.8 | 49.7 |
| C_rrf | 0.500 | 0.528 | 0.111 | 0.378 | 0.403 | 63.1 | 86.6 |
| D_rrf_rerank | 0.694 | 0.778 | 0.156 | 0.471 | 0.478 | 789.7 | 872.0 |
| E_rrf_rerank_mmr | 0.611 | 0.778 | 0.133 | 0.476 | 0.447 | 790.4 | 870.1 |
| C_rrf_mmr | 0.444 | 0.500 | 0.100 | 0.375 | 0.385 | 63.2 | 77.8 |
| E_mmr_0.9 | 0.778 | 0.778 | 0.167 | 0.478 | 0.508 | 789.3 | 873.9 |
| B_bm25_nonzero | 0.306 | 0.417 | 0.078 | 0.214 | 0.193 | 34.8 | 54.0 |
| C_rrf_nonzero | 0.500 | 0.528 | 0.111 | 0.378 | 0.403 | 64.0 | 79.2 |
| D_rrf_rerank_nonzero | 0.694 | 0.778 | 0.156 | 0.471 | 0.478 | 793.6 | 876.7 |
| D_full_text | 0.639 | 0.778 | 0.133 | 0.465 | 0.456 | 1354.7 | 1511.1 |
| E_full_text | 0.667 | 0.778 | 0.144 | 0.473 | 0.466 | 1382.5 | 1528.0 |
| P_rrf | 0.556 | 0.583 | 0.122 | 0.434 | 0.458 | 62.4 | 78.5 |
| P_rrf_mmr | 0.500 | 0.556 | 0.111 | 0.431 | 0.441 | 64.1 | 78.7 |
| P_rrf_rerank | 0.694 | 0.778 | 0.156 | 0.471 | 0.478 | 795.4 | 874.6 |
| P_rrf_rerank_mmr | 0.611 | 0.778 | 0.133 | 0.476 | 0.447 | 791.5 | 875.4 |

## recall@5 by category

| Category | A_semantic | B_bm25 | C_rrf | D_rrf_rerank | E_rrf_rerank_mmr |
|---|---|---|---|---|---|
| behaviour | 0.83 | 0.00 | 0.67 | 0.50 | 0.83 |
| config | 0.00 | 0.50 | 0.50 | 1.00 | 0.50 |
| cross_file | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| errors | 0.33 | 0.50 | 0.33 | 0.33 | 0.17 |
| external | 0.33 | 0.00 | 0.33 | 1.00 | 0.67 |
| lookup | 1.00 | 0.67 | 0.67 | 1.00 | 1.00 |
| transformation | 1.00 | 0.50 | 1.00 | 1.00 | 1.00 |

## mrr@10 by category

| Category | A_semantic | B_bm25 | C_rrf | D_rrf_rerank | E_rrf_rerank_mmr |
|---|---|---|---|---|---|
| behaviour | 0.48 | 0.06 | 0.70 | 0.72 | 0.73 |
| config | 0.00 | 0.25 | 0.12 | 0.62 | 0.58 |
| cross_file | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 |
| errors | 0.17 | 0.42 | 0.33 | 0.12 | 0.11 |
| external | 0.24 | 0.00 | 0.08 | 0.29 | 0.29 |
| lookup | 0.83 | 0.50 | 0.67 | 1.00 | 1.00 |
| transformation | 0.60 | 0.22 | 0.60 | 0.42 | 0.50 |

## Paired differences (bootstrap 95% interval, exploratory)

| Pair | metric | difference | interval | better/worse/same |
|---|---|---|---|---|
| C_rrf - A_semantic | recall@5 | -0.028 | [-0.194, +0.139] | 1/2/15 |
| C_rrf - A_semantic | mrr@10 | +0.025 | [-0.087, +0.152] | 3/5/10 |
| C_rrf - A_semantic | ndcg@5 | +0.024 | [-0.091, +0.137] | 3/3/12 |
| C_rrf - B_bm25 | recall@5 | +0.194 | [+0.000, +0.417] | 4/1/13 |
| C_rrf - B_bm25 | mrr@10 | +0.165 | [-0.046, +0.370] | 8/2/8 |
| C_rrf - B_bm25 | ndcg@5 | +0.210 | [+0.052, +0.389] | 7/2/9 |
| D_rrf_rerank - C_rrf | recall@5 | +0.194 | [-0.028, +0.417] | 5/1/12 |
| D_rrf_rerank - C_rrf | mrr@10 | +0.093 | [-0.136, +0.320] | 9/3/6 |
| D_rrf_rerank - C_rrf | ndcg@5 | +0.076 | [-0.139, +0.280] | 8/3/7 |
| E_rrf_rerank_mmr - D_rrf_rerank | recall@5 | -0.083 | [-0.306, +0.139] | 2/3/13 |
| E_rrf_rerank_mmr - D_rrf_rerank | mrr@10 | +0.005 | [-0.026, +0.039] | 4/4/10 |
| E_rrf_rerank_mmr - D_rrf_rerank | ndcg@5 | -0.031 | [-0.125, +0.056] | 4/4/10 |
| E_rrf_rerank_mmr - C_rrf | recall@5 | +0.111 | [-0.083, +0.306] | 4/1/13 |
| E_rrf_rerank_mmr - C_rrf | mrr@10 | +0.098 | [-0.127, +0.321] | 9/3/6 |
| E_rrf_rerank_mmr - C_rrf | ndcg@5 | +0.044 | [-0.154, +0.240] | 7/3/8 |
| P_rrf_rerank - P_rrf | recall@5 | +0.139 | [-0.083, +0.361] | 4/1/13 |
| P_rrf_rerank - P_rrf | mrr@10 | +0.037 | [-0.166, +0.233] | 8/3/7 |
| P_rrf_rerank - P_rrf | ndcg@5 | +0.020 | [-0.165, +0.187] | 7/3/8 |
| C_rrf_nonzero - C_rrf | recall@5 | +0.000 | [+0.000, +0.000] | 0/0/18 |
| C_rrf_nonzero - C_rrf | mrr@10 | +0.000 | [+0.000, +0.000] | 0/0/18 |
| C_rrf_nonzero - C_rrf | ndcg@5 | +0.000 | [+0.000, +0.000] | 0/0/18 |
| D_full_text - D_rrf_rerank | recall@5 | -0.056 | [-0.167, +0.000] | 0/1/17 |
| D_full_text - D_rrf_rerank | mrr@10 | -0.006 | [-0.042, +0.039] | 1/5/12 |
| D_full_text - D_rrf_rerank | ndcg@5 | -0.023 | [-0.080, +0.026] | 1/4/13 |
