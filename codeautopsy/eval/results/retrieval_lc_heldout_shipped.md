# Retrieval benchmark: langchain_community @ 79a64207f590, split heldout

Dataset lc-0.2.5-v1, 17912 chunks, evaluated 2026-12-20T13:57:40+00:00.

| Configuration | recall@5 | recall@10 | precision@5 | mrr@10 | ndcg@5 | median ms | p95 ms |
|---|---|---|---|---|---|---|---|
| default | 0.471 | 0.588 | 0.106 | 0.280 | 0.314 | 65.1 | 79.4 |
| P_rrf | 0.471 | 0.588 | 0.106 | 0.280 | 0.314 | 66.3 | 77.4 |
| C_rrf | 0.471 | 0.588 | 0.106 | 0.254 | 0.295 | 62.0 | 84.9 |

## recall@5 by category

| Category | C_rrf |
|---|---|
| behaviour | 1.00 |
| config | 0.33 |
| cross_file | 0.00 |
| errors | 0.50 |
| external | 0.50 |
| lookup | 1.00 |
| transformation | 0.33 |

## mrr@10 by category

| Category | C_rrf |
|---|---|
| behaviour | 0.62 |
| config | 0.08 |
| cross_file | 0.00 |
| errors | 0.22 |
| external | 0.25 |
| lookup | 0.75 |
| transformation | 0.12 |

## Paired differences (bootstrap 95% interval, exploratory)

| Pair | metric | difference | interval | better/worse/same |
|---|---|---|---|---|
