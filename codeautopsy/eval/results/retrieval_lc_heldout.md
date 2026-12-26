# Retrieval benchmark: langchain_community @ 79a64207f590, split heldout

Dataset lc-0.2.5-v1, 17912 chunks, evaluated 2026-12-20T13:50:10+00:00.

| Configuration | recall@5 | recall@10 | precision@5 | mrr@10 | ndcg@5 | median ms | p95 ms |
|---|---|---|---|---|---|---|---|
| A_semantic | 0.471 | 0.676 | 0.106 | 0.374 | 0.376 | 15.8 | 16.7 |
| B_bm25 | 0.147 | 0.206 | 0.035 | 0.091 | 0.103 | 26.2 | 42.3 |
| C_rrf | 0.471 | 0.588 | 0.106 | 0.254 | 0.295 | 61.3 | 75.5 |
| D_rrf_rerank | 0.588 | 0.647 | 0.118 | 0.303 | 0.361 | 760.5 | 856.6 |
| E_rrf_rerank_mmr | 0.529 | 0.647 | 0.106 | 0.298 | 0.336 | 769.1 | 864.1 |
| C_rrf_mmr | 0.412 | 0.588 | 0.094 | 0.239 | 0.259 | 63.1 | 79.5 |
| E_mmr_0.9 | 0.588 | 0.706 | 0.118 | 0.326 | 0.376 | 771.4 | 860.3 |
| B_bm25_nonzero | 0.147 | 0.206 | 0.035 | 0.091 | 0.103 | 29.1 | 53.8 |
| C_rrf_nonzero | 0.471 | 0.588 | 0.106 | 0.254 | 0.295 | 62.4 | 81.2 |
| D_rrf_rerank_nonzero | 0.588 | 0.647 | 0.118 | 0.303 | 0.361 | 774.1 | 861.8 |
| D_full_text | 0.588 | 0.647 | 0.118 | 0.335 | 0.387 | 1327.4 | 1579.7 |
| E_full_text | 0.529 | 0.647 | 0.106 | 0.325 | 0.358 | 1400.6 | 1659.0 |
| P_rrf | 0.471 | 0.588 | 0.106 | 0.280 | 0.314 | 70.8 | 88.4 |
| P_rrf_mmr | 0.412 | 0.588 | 0.094 | 0.277 | 0.288 | 68.1 | 83.9 |
| P_rrf_rerank | 0.588 | 0.647 | 0.118 | 0.303 | 0.361 | 855.3 | 1005.7 |
| P_rrf_rerank_mmr | 0.529 | 0.647 | 0.106 | 0.298 | 0.336 | 825.3 | 928.8 |

## recall@5 by category

| Category | A_semantic | B_bm25 | C_rrf | D_rrf_rerank | E_rrf_rerank_mmr |
|---|---|---|---|---|---|
| behaviour | 1.00 | 0.00 | 1.00 | 1.00 | 1.00 |
| config | 0.33 | 0.00 | 0.33 | 0.67 | 0.33 |
| cross_file | 0.00 | 0.17 | 0.00 | 0.00 | 0.00 |
| errors | 0.50 | 0.00 | 0.50 | 1.00 | 1.00 |
| external | 0.50 | 0.00 | 0.50 | 0.50 | 0.50 |
| lookup | 0.50 | 1.00 | 1.00 | 1.00 | 1.00 |
| transformation | 0.67 | 0.00 | 0.33 | 0.33 | 0.33 |

## mrr@10 by category

| Category | A_semantic | B_bm25 | C_rrf | D_rrf_rerank | E_rrf_rerank_mmr |
|---|---|---|---|---|---|
| behaviour | 1.00 | 0.05 | 0.62 | 0.29 | 0.38 |
| config | 0.20 | 0.00 | 0.08 | 0.33 | 0.17 |
| cross_file | 0.04 | 0.07 | 0.00 | 0.09 | 0.10 |
| errors | 0.32 | 0.00 | 0.22 | 0.29 | 0.35 |
| external | 0.50 | 0.00 | 0.25 | 0.50 | 0.50 |
| lookup | 0.58 | 0.62 | 0.75 | 0.75 | 0.75 |
| transformation | 0.28 | 0.00 | 0.12 | 0.07 | 0.11 |

## Paired differences (bootstrap 95% interval, exploratory)

| Pair | metric | difference | interval | better/worse/same |
|---|---|---|---|---|
| C_rrf - A_semantic | recall@5 | +0.000 | [-0.176, +0.176] | 1/1/15 |
| C_rrf - A_semantic | mrr@10 | -0.121 | [-0.236, -0.018] | 1/9/7 |
| C_rrf - A_semantic | ndcg@5 | -0.081 | [-0.200, +0.044] | 1/6/10 |
| C_rrf - B_bm25 | recall@5 | +0.324 | [+0.088, +0.588] | 6/1/10 |
| C_rrf - B_bm25 | mrr@10 | +0.162 | [+0.051, +0.302] | 9/1/7 |
| C_rrf - B_bm25 | ndcg@5 | +0.192 | [+0.048, +0.351] | 7/1/9 |
| D_rrf_rerank - C_rrf | recall@5 | +0.118 | [+0.000, +0.294] | 2/0/15 |
| D_rrf_rerank - C_rrf | mrr@10 | +0.049 | [-0.087, +0.168] | 7/3/7 |
| D_rrf_rerank - C_rrf | ndcg@5 | +0.067 | [-0.051, +0.188] | 5/2/10 |
| E_rrf_rerank_mmr - D_rrf_rerank | recall@5 | -0.059 | [-0.176, +0.000] | 0/1/16 |
| E_rrf_rerank_mmr - D_rrf_rerank | mrr@10 | -0.004 | [-0.060, +0.046] | 4/3/10 |
| E_rrf_rerank_mmr - D_rrf_rerank | ndcg@5 | -0.025 | [-0.112, +0.036] | 3/3/11 |
| E_rrf_rerank_mmr - C_rrf | recall@5 | +0.059 | [+0.000, +0.176] | 1/0/16 |
| E_rrf_rerank_mmr - C_rrf | mrr@10 | +0.045 | [-0.086, +0.161] | 8/3/6 |
| E_rrf_rerank_mmr - C_rrf | ndcg@5 | +0.041 | [-0.068, +0.154] | 5/2/10 |
| P_rrf_rerank - P_rrf | recall@5 | +0.118 | [+0.000, +0.294] | 2/0/15 |
| P_rrf_rerank - P_rrf | mrr@10 | +0.022 | [-0.124, +0.158] | 7/4/6 |
| P_rrf_rerank - P_rrf | ndcg@5 | +0.047 | [-0.080, +0.176] | 5/3/9 |
| C_rrf_nonzero - C_rrf | recall@5 | +0.000 | [+0.000, +0.000] | 0/0/17 |
| C_rrf_nonzero - C_rrf | mrr@10 | +0.000 | [+0.000, +0.000] | 0/0/17 |
| C_rrf_nonzero - C_rrf | ndcg@5 | +0.000 | [+0.000, +0.000] | 0/0/17 |
| D_full_text - D_rrf_rerank | recall@5 | +0.000 | [+0.000, +0.000] | 0/0/17 |
| D_full_text - D_rrf_rerank | mrr@10 | +0.032 | [-0.028, +0.122] | 2/3/12 |
| D_full_text - D_rrf_rerank | ndcg@5 | +0.026 | [-0.020, +0.094] | 2/2/13 |
