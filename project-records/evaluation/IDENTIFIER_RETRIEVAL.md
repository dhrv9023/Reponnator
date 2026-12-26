# Identifier-aware retrieval (Step 1)

**Status: held-out accuracy is NOT verified.** The new questions and labels were written by the assistant that
implemented the tokenizer. No human has reviewed them, and the 24 held-out questions have not been run.

## What changed
- `rag/tokenization.py` (`identifier-2`): one tokenizer for chunks and queries. It keeps the whole identifier and
  adds its words (camelCase, PascalCase, acronym ends, snake_case, dots, digits), all Porter-stemmed.
- `rag/query_processor.py`: keywords are taken from the question as typed. They were taken from the lowercased
  question, which erased camelCase before BM25 saw it.
- `rag/cache_layer.py`: the answer-cache key carries the tokenizer version and the name-field weight.
- `BM25_NAME_WEIGHT` (default `0`): optional second BM25 field over symbol name and file path.

The BM25 index is built in memory when a retriever loads, so there is no stored index to migrate. Embeddings,
chunk IDs, chunks and ChromaDB stores are unchanged. A running server picks up the change on restart.

The development numbers below use the v1 labels; 16 labels were corrected afterwards (v2) and not re-measured.

## Recommendation
Keep **hybrid RRF + name lookup, reranker off, MMR off, name field off**, now with the new tokenizer. It is the
best or tied-best configuration on recall@5, MRR and nDCG@5 on both sets below. On the Mealie development split
its lead over semantic-only is within noise, and held-out confirmation is pending.

## Results
Mealie v3.33.0 (`43922816`, 682 files, 8,725 chunks, `all-MiniLM-L6-v2`), **development split**, 23 answerable
questions, 44 referenced pieces of evidence. "Old" is the previous whitespace tokenizer on the same chunks.

| Configuration | R@5 | R@10 | P@5 | MRR | nDCG@5 | median / p95 ms |
|---|---|---|---|---|---|---|
| Semantic | .446 | .620 | .148 | .401 | .382 | 18 / 21 |
| BM25 old | .239 | .283 | .087 | .288 | .183 | 10 / 17 |
| BM25 new | .370 | .500 | .113 | .307 | .305 | 12 / 18 |
| RRF, old BM25 | .380 | .467 | .130 | .411 | .314 | 35 / 45 |
| RRF, new BM25 | .467 | .576 | .157 | .432 | .419 | 36 / 45 |
| Default, old | .402 | .489 | .130 | .411 | .330 | 33 / 40 |
| **Default, new** | **.467** | **.576** | **.157** | **.462** | **.446** | 35 / 45 |
| Default + reranker (no MMR) | .402 | .591 | .139 | .433 | .365 | 781 / 915 |

LangChain community (the earlier set, **already seen**, 35 answerable; a regression check, not an evaluation).
The tokenizer was motivated by misses on this set, so expect these gains to be optimistic.

| Configuration | R@5 | MRR | nDCG@5 | median ms |
|---|---|---|---|---|
| Semantic | .500 | .364 | .377 | 17 |
| BM25 old → new | .229 → .529 | .154 → .407 | .149 → .421 | 26 → 31 |
| Default old → new | .514 → .629 | .359 → .423 | .388 → .469 | 57 → 68 |

Five-question `itsdangerous` regression, default configuration: R@5 .60 → .62, MRR .80 → .80, nDCG@5 .63 → .64.

### Candidate generation
| Evidence present among candidates | Mealie dev (of 44) | LangChain (of 43) |
|---|---|---|
| BM25 old → new | 10 → 18 | 12 → 24 |
| Semantic + BM25 + name lookup, old → new | 27 → 28 | 29 → 30 |

BM25 finds far more on its own, but semantic search already had most of it, so the combined pool grew by one
piece in each set. The hybrid gain comes mostly from better agreement between the two rankings.

Of the 26 pieces the new default misses in the Mealie top 5, **16 never become candidates** and 10 are ranked
too low. The reranker moves 12 candidates that it should not out of reach.

### By category (Mealie dev, default)
Exact symbol (R@5 .83, MRR 1.00) and partial identifier (.67, .61) are the strongest. API routing and
architecture are **zero** in every configuration, and cross-file is .12. These categories have 1–3 questions
each, so read them as examples, not rates.

## Name lookup
It returned 2 relevant chunks out of 7 on Mealie dev and 4 of 6 on LangChain. It lifted dev MRR (.432 → .462).
- It fires on ordinary words (`login`, `get`, `client`, `entries`) that are also symbol names.
- It matches only the full key, so `verify_password` does not find `CredentialsProvider.verify_password`.

## Separate name/path field
Chunk text already begins with the file path and qualified name, so the second field counts them twice. On dev,
weight 0.5 helped BM25 alone slightly on R@5 and MRR and lost on R@10; weight 1 made the default slightly worse.
It stays off, and is not built unless enabled.

## Cost
| BM25 index | old | new |
|---|---|---|
| Memory, 8,725 / 17,912 chunks | 21 / 40 MB | 14 / 28 MB |
| Build time, 8,725 / 17,912 chunks | 0.2 / 0.7 s | 1.2 / 2.4 s |

Query latency rises by about 2 ms (Mealie) to 10 ms (LangChain). Measured on one laptop, warm, CPU.

## Limits
- Labels are unreviewed; 25 development questions; differences of a few points are noise.
- Some questions that improved with the old tokenizer got worse (for example paging and token lifetime).
- BM25 returns hits for unanswerable questions too; nothing here makes retrieval abstain.
- Non-ASCII identifiers are kept whole, not split. Words that are not identifiers still match only by stem.
- Models and chunking are unchanged: the embedder truncates many chunks at 1024 characters.

## Human review, then held-out
See [HELDOUT_EVALUATION.md](HELDOUT_EVALUATION.md): review, freeze, run once. Name lookup findings and a proposed
correction are in [NAME_LOOKUP_PROPOSAL.md](NAME_LOOKUP_PROPOSAL.md).

To reproduce the development run, clone Mealie at the pinned commit (sparse: `mealie/`, `tests/`, root files)
into a scratch folder and use `python -m eval.retrieval_benchmark build` then `run`. Nothing from it is executed.
Raw results: `codeautopsy/eval/results/step1_*.json`.

## Structure chunks and exact-evidence scoring (Step 2)

The results above use the earlier index and the earlier matching rule. This section replaces them as the baseline.

**Indexing change.** `chunking/structure.py` adds `module_context` and `class_context` chunks for module-level
statements and class bodies: assignments, annotated fields, registries, and setup or registration calls. It uses
Python's `ast`; other languages get none. Function, method, class-summary, file-summary and import chunks are
unchanged (all 8,725 Mealie chunks are identical), and 1,223 chunks are added. Credential literals in the new chunks
are masked. An existing index needs `chunk --force` to gain them.

**Scoring change.** Only a chunk that holds the referenced line counts. See `HELDOUT_EVALUATION.md` for the classes.

**Mealie development questions** (23 answerable, v2 labels, `default` configuration; no held-out retrieval):

| | Old index | With structure chunks |
|---|---|---|
| Exact Recall@5 | 0.446 | 0.424 |
| Exact Recall@10 | 0.554 | 0.576 |
| Exact MRR@10 | 0.418 | 0.412 |
| Summary-only Recall@5 / MRR@10 | 0.022 / 0.043 | 0.022 / 0.043 |
| References with an exact chunk | 41 of 46 | 44 of 46 |
| Best possible mean recall | 0.877 | 0.964 |
| References in the candidate pool (semantic, BM25, name lookup) | 25 of 46 | 25 of 46 |
| Top-5 misses: never a candidate / ranked too low | 21 / 8 | 21 / 9 |

**Reading.** Indexing improved; retrieval did not. The new chunks make more evidence reachable, but retrieval does not
yet bring it into the candidates, and the extra chunks compete for places: two development questions lose ground at
rank 5. With 23 questions these differences are a question or two, not evidence of a trend. No retrieval setting was
changed in response.

## Indexed hai, phir bhi candidate kyun nahi banta (candidate-generation investigation)

Sirf development questions (23 answerable, 46 gold references). Held-out retrieval nahi chala.

### Wiring: naye 1,223 chunks har jagah pahunchte hain
| Jagah | Count / result |
|---|---|
| `chunks.jsonl` aur manifest | 9,948 chunks, naye 1,223 (520 `module_context`, 703 `class_context`) |
| BM25 documents | 9,948; koi khaali nahi |
| Vector index | 9,948 wahi ids, wahi text; zero vector koi nahi |
| Embeddings stale? | Nahi. 9,948 stored vectors, pehle 1,024 characters dobara embed karne par cosine 1.0 |
| Name lookup | `chunk_index.json` me 1,223 entries hain, par naam `X::L10-20` jaisa hai, to koi sawaal unse match nahi karta |
| `defined_symbols` | Sirf metadata. Alag se index nahi hota; naam tabhi searchable hai jab chunk ke text me ho |
| Metadata filter / dedup | Koi filter structure chunks ko nahi hataata. Dedup sirf `chunk_id` se (RRF); content dedup nahi |
| Score kis text par | BM25: poora chunk. Semantic: pehle 1,024 characters, phir model ke 256 wordpieces. Reranker off |

1,024 se lambe 260 chunks hain (250 function pieces). Kisi dev gold line ko is cut ne nahi chhupaya. Vector search
approximate (HNSW) hai: 25 sawaalon me exact top 15 ke 7 slot chhoote, gold koi nahi.

### Backend recall aur fused candidate recall
**Backend recall** = ek backend ne apni limit ke andar gold diya ya nahi. **Candidate union recall** = kisi bhi
backend ne diya ya nahi. Union me na ho to ranking kuch nahi kar sakti.

| 46 references | Purana index | Naya index | Naya + fix |
|---|---|---|---|
| Exact chunk maujood | 41 | 44 | 44 |
| BM25 (top 10) | 16 | 14 | 15 |
| Semantic (top 15) | 24 | 25 | 25 |
| Name lookup | 1 | 1 | 1 |
| Candidate union | 25 | 25 | 26 |
| Final top 5 / top 10 | 17 / 22 | 16 / 23 | 17 / 24 |

### Miss ke prakaar (naya index)
| Prakaar | Matlab | Refs | Fix ke baad |
|---|---|---|---|
| A | Exact chunk hi nahi (class header sirf summary me rewrite hua hai) | 2 | 2 |
| B | Dono backends ki limit ke bahar | 16 | 15 |
| F | Semantic limit ke bahar aur BM25 ka ek bhi token common nahi (vocabulary mismatch) | 3 | 3 |
| C | Union/dedup me kho gaya | 0 | 0 |
| D | Candidate tha, fusion ne 5 ke neeche rakha | 9 | 9 |
| E | Reranker ne bigaada (reranker off hai) | 0 | 0 |

**Union bug nahi, limit bhi ilaaj nahi.** C zero hai. BM25 limit 15/20/30/50 karne par union 25 se 27/29/30/31 hua,
par Recall@5 0.424 se gir kar 0.391-0.413 raha. Semantic limit 25/30/50 par 0.370. Zyada candidates matlab zyada
competition.

**D ka pattern.** 9 me se 6 gold sirf ek backend se aaye (sab semantic se). RRF me do signal wala chunk ek signal
wale ko aam taur par hara deta hai. Ye ranking ki dikkat hai, candidate ki nahi.

### Char case
| Sawaal | Wajah |
|---|---|
| m09 | Top 5 me naya `PostgresProvider` class-fields chunk aata hai (semantic 6, BM25 3). Gold method (11, 9) 8th par gaya. Wo duplicate nahi: fields alag jaankari hain, par jawab nahi. Do test-parameter chunks (6th, 7th) aapas me lagbhag same kism ke hain |
| m29 | Doosra gold semantic 4 par hai, BM25 18 par (limit 10). Ek hi signal, isliye fused 8. Ranking ki dikkat |
| m35 | Gold 3rd se 7th. Purane index me use BM25 10th mila tha; naye `User` class-fields chunk jaise competitors ne use BM25 top 10 se bahar (12th) kar diya, doosra signal chala gaya |
| m43 | Registration chunk indexed hai. BM25 11th (limit 10), semantic 998th. Sawaal ka "added" token `ad` banta tha, code ka `add_middleware` token `add` |
| m45 | Registry chunk me `RegisteredParser`, `NLPParser`, `BruteForceParser` BM25 aur vector dono ko dikhte hain, par sawaal ye shabd use nahi karta. "parsing" ka token `pars`, identifiers ka `parser`. Sirf "ingredient" common. BM25 817th, semantic 38th |

LLM ke bina query expansion aur HyDE nahi chalte, to sawaal ke shabd code ke shabdon me nahi badalte.

### Ek chhota fix: `BM25_REJOIN_DOUBLED_STEMS` (experimental, default off)
**Experimental.** Current baseline = naya index, flag off: Recall@5 0.424, Recall@10 0.576, MRR@10 0.412, candidate
recall 25/46. Faisla independent label review ke baad hi hoga. Held-out retrieval nahi chala.
Porter stemmer "added"/"adding" ko `ad` banata hai par "add" ko `add` hi rakhta hai. Fix un dono ko `add` banata hai
(isi tarah "erred" -> `err`). `rag/tokenization.py::tokenize_rejoined`; default tokenizer, default settings aur
held-out config list nahi badle.

| Mealie dev, 23 sawaal, `default` | Purana index | Naya index | Naya + fix |
|---|---|---|---|
| Exact Recall@5 | 0.446 | 0.424 | 0.467 |
| Exact Recall@10 | 0.554 | 0.576 | 0.620 |
| Exact MRR@10 | 0.418 | 0.412 | 0.434 |
| nDCG@5 | 0.410 | 0.392 | 0.419 |
| Summary-only Recall@5 / @10 | 0.022 / 0.022 | 0.022 / 0.022 | 0.022 / 0.022 |
| Kabhi candidate nahi bane (46 me se) | 21 | 21 | 20 |
| Candidate the, top 5 ke bahar | 8 | 9 | 9 |

**Saavdhani.** Poora fayda ek sawaal (m43: Recall@5 0 -> 1, MRR 0 -> 0.5) se hai, aur fix usi sawaal ko dekh kar
mila. Baaki kisi dev sawaal ka top 10 nahi badla; purane index par koi metric nahi badla. `B_bm25` akele 0.326 ->
0.370 Recall@5. Latency me farak nahi (alternating run: median 34.3 vs 34.4 ms). BM25 index memory me ek hi banta
hai; vocabulary/postings par koi badi badhot nahi. Ise default banane ka faisla abhi nahi hua.

### Jo nahi badla (alternatives, naape bina claim nahi)
- **D ke liye:** single-signal candidates ke liye RRF handling.
- **B/F ke liye:** symbol/identifier words ka alag field, `-er`/`-ing` ko jodna, ya LLM query expansion.
- **Semantic ke liye:** lambe input wala embedding model.

### Exact evidence kaise naapte hain
Referenced poori source line chunk ke text me ho aur chunk ki line range ke andar ho, tabhi `exact_source`.
Trace dobara chalane ke liye: `python -m eval.candidate_trace --dataset <dev-only>.json --workdir <work> --out <new>.json`
(held-out sawaal wali file par mana kar deta hai).
