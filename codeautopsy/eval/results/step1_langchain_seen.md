# Retrieval benchmark: langchain_community @ 79a64207f590, split all

Dataset lc-0.2.5-v1, 17912 chunks, evaluated 2026-12-20T14:38:51+00:00.

| Configuration | recall@5 | recall@10 | precision@5 | mrr@10 | ndcg@5 | median ms | p95 ms |
|---|---|---|---|---|---|---|---|
| A_semantic | 0.500 | 0.657 | 0.114 | 0.364 | 0.377 | 16.9 | 18.6 |
| B_bm25_old | 0.229 | 0.314 | 0.057 | 0.154 | 0.149 | 26.4 | 43.4 |
| B_bm25 | 0.529 | 0.638 | 0.120 | 0.407 | 0.421 | 30.7 | 40.0 |
| C_rrf_old | 0.486 | 0.557 | 0.109 | 0.318 | 0.350 | 53.3 | 67.5 |
| C_rrf | 0.629 | 0.671 | 0.137 | 0.416 | 0.464 | 63.1 | 95.5 |
| default_old | 0.514 | 0.586 | 0.114 | 0.359 | 0.388 | 57.2 | 93.8 |
| default | 0.629 | 0.671 | 0.137 | 0.423 | 0.469 | 67.8 | 91.3 |

## recall@5 by category

| Category | A_semantic | B_bm25_old | B_bm25 | C_rrf_old | C_rrf | default |
|---|---|---|---|---|---|---|
| behaviour | 0.90 | 0.00 | 0.60 | 0.80 | 0.80 | 0.80 |
| config | 0.20 | 0.20 | 0.80 | 0.40 | 0.80 | 0.80 |
| cross_file | 0.00 | 0.10 | 0.10 | 0.00 | 0.00 | 0.00 |
| errors | 0.40 | 0.30 | 0.60 | 0.40 | 0.60 | 0.60 |
| external | 0.40 | 0.00 | 0.20 | 0.40 | 0.60 | 0.60 |
| lookup | 0.80 | 0.80 | 1.00 | 0.80 | 1.00 | 1.00 |
| transformation | 0.80 | 0.20 | 0.40 | 0.60 | 0.60 | 0.60 |

## mrr@10 by category

| Category | A_semantic | B_bm25_old | B_bm25 | C_rrf_old | C_rrf | default |
|---|---|---|---|---|---|---|
| behaviour | 0.69 | 0.05 | 0.33 | 0.67 | 0.70 | 0.70 |
| config | 0.12 | 0.10 | 0.67 | 0.10 | 0.33 | 0.28 |
| cross_file | 0.02 | 0.04 | 0.23 | 0.00 | 0.00 | 0.00 |
| errors | 0.23 | 0.25 | 0.26 | 0.29 | 0.30 | 0.30 |
| external | 0.34 | 0.00 | 0.15 | 0.15 | 0.31 | 0.31 |
| lookup | 0.73 | 0.55 | 0.90 | 0.70 | 0.90 | 1.00 |
| transformation | 0.41 | 0.09 | 0.30 | 0.31 | 0.38 | 0.38 |

## Paired differences (bootstrap 95% interval, exploratory)

| Pair | metric | difference | interval | better/worse/same |
|---|---|---|---|---|
| C_rrf - A_semantic | recall@5 | +0.129 | [-0.014, +0.271] | 6/2/27 |
| C_rrf - A_semantic | mrr@10 | +0.053 | [-0.023, +0.132] | 9/6/20 |
| C_rrf - A_semantic | ndcg@5 | +0.086 | [+0.001, +0.178] | 9/4/22 |
| C_rrf - B_bm25 | recall@5 | +0.100 | [+0.000, +0.229] | 4/1/30 |
| C_rrf - B_bm25 | mrr@10 | +0.009 | [-0.126, +0.145] | 11/9/15 |
| C_rrf - B_bm25 | ndcg@5 | +0.043 | [-0.077, +0.172] | 9/7/19 |
| B_bm25 - B_bm25_old | recall@5 | +0.300 | [+0.129, +0.486] | 12/2/21 |
| B_bm25 - B_bm25_old | mrr@10 | +0.253 | [+0.114, +0.391] | 20/3/12 |
| B_bm25 - B_bm25_old | ndcg@5 | +0.272 | [+0.140, +0.407] | 17/3/15 |
| C_rrf - C_rrf_old | recall@5 | +0.143 | [+0.029, +0.257] | 5/0/30 |
| C_rrf - C_rrf_old | mrr@10 | +0.099 | [+0.006, +0.195] | 14/3/18 |
| C_rrf - C_rrf_old | ndcg@5 | +0.114 | [+0.027, +0.208] | 13/2/20 |
| default - default_old | recall@5 | +0.114 | [+0.029, +0.229] | 4/0/31 |
| default - default_old | mrr@10 | +0.064 | [-0.015, +0.142] | 13/3/19 |
| default - default_old | ndcg@5 | +0.081 | [+0.008, +0.156] | 12/2/21 |
| default - C_rrf | recall@5 | +0.000 | [+0.000, +0.000] | 0/0/35 |
| default - C_rrf | mrr@10 | +0.007 | [-0.017, +0.043] | 1/2/32 |
| default - C_rrf | ndcg@5 | +0.005 | [-0.013, +0.032] | 1/2/32 |
| default - A_semantic | recall@5 | +0.129 | [-0.014, +0.271] | 6/2/27 |
| default - A_semantic | mrr@10 | +0.060 | [-0.024, +0.151] | 9/7/19 |
| default - A_semantic | ndcg@5 | +0.091 | [-0.001, +0.194] | 9/5/21 |

## Candidate coverage (referenced evidence present anywhere in the candidates)

| Source | refs covered | of |
|---|---|---|
| semantic | 26 | 43 |
| name_lookup | 4 | 43 |
| bm25_old | 12 | 43 |
| union_old | 29 | 43 |
| bm25_new | 24 | 43 |
| union_new | 30 | 43 |

## Why referenced evidence misses the top 5

| Configuration | found | candidate_generation | ranking | reranking | not_in_top10 |
|---|---|---|---|---|---|
| A_semantic | 18 | 0 | 6 | 0 | 19 |
| B_bm25_old | 9 | 0 | 3 | 0 | 31 |
| B_bm25 | 19 | 0 | 5 | 0 | 19 |
| C_rrf_old | 17 | 14 | 12 | 0 | 0 |
| C_rrf | 22 | 13 | 8 | 0 | 0 |
| default | 22 | 13 | 8 | 0 | 0 |
