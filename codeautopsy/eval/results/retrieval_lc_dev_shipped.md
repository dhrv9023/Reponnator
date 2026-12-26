# Retrieval benchmark: langchain_community @ 79a64207f590, split dev

Dataset lc-0.2.5-v1, 17912 chunks, evaluated 2026-12-20T13:56:34+00:00.

| Configuration | recall@5 | recall@10 | precision@5 | mrr@10 | ndcg@5 | median ms | p95 ms |
|---|---|---|---|---|---|---|---|
| default | 0.556 | 0.583 | 0.122 | 0.434 | 0.458 | 62.7 | 91.8 |
| P_rrf | 0.556 | 0.583 | 0.122 | 0.434 | 0.458 | 65.1 | 80.3 |
| C_rrf | 0.500 | 0.528 | 0.111 | 0.378 | 0.403 | 62.7 | 103.6 |

## recall@5 by category

| Category | C_rrf |
|---|---|
| behaviour | 0.67 |
| config | 0.50 |
| cross_file | 0.00 |
| errors | 0.33 |
| external | 0.33 |
| lookup | 0.67 |
| transformation | 1.00 |

## mrr@10 by category

| Category | C_rrf |
|---|---|
| behaviour | 0.70 |
| config | 0.12 |
| cross_file | 0.00 |
| errors | 0.33 |
| external | 0.08 |
| lookup | 0.67 |
| transformation | 0.60 |

## Paired differences (bootstrap 95% interval, exploratory)

| Pair | metric | difference | interval | better/worse/same |
|---|---|---|---|---|
