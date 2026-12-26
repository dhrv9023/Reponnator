# Answer correctness: forensic audit

Date: 2026-12-26. Scope: why CodeAutopsy gives wrong or half-right answers, before anything was changed. Section 10 was added later the same day, after the held-out runs showed causes that sections 1 to 9 had missed. Fixes and their results are in [ANSWER_QUALITY_RESULTS.md](ANSWER_QUALITY_RESULTS.md).

## 1. The short answer

The deciding code reached the model in **81 of 85** answerable questions. Of the 18 answers that were not fully right, **14 had that code in the prompt**. For questions that name a function, class or file, the main problem is therefore how a small local model reads and words code, not search.

**For questions that describe code without naming it, search is a second real problem.** The 92 questions hid that, because most of them name something. There the deciding code arrived in only 17 of 25 cases (section 10).

Four defects of our own made this worse:

1. The evidence for the same question changed from one start of the server to the next.
2. The prompt asked for a yes/no verdict first, also when the question was not a yes/no question.
3. Unneeded neighbours and tests filled the prompt.
4. The source list showed ten places, of which about one in four held the deciding code.

## 2. What was measured

| Item | Value |
|---|---|
| Questions | 92 on 9 public repositories (Python, TypeScript, Go, C++): 85 answerable from code, 7 about things that do not exist in the code |
| Model | `qwen2.5:3b` through Ollama, temperature 0, 4 GB GPU |
| Traced per question | results of each search, fused ranking, graph neighbours, final prompt, raw answer, guard verdicts, cited lines, time per step |
| Grading | by hand against expectations written from the source. An answer that contradicts itself counts as **partial**, even when the right value is in it |

## 3. The pipeline as it is

```
question
  -> cache?  -> follow-up rewriting (rules, earlier questions only)
  -> type, names, keywords  -> invented code sample (model call, some types)
  -> vector search 15 + BM25 10 + name lookup + sample search 8  -> rank fusion -> top 10
  -> call-graph neighbours (some questions, up to 6)
  -> exact source: real lines, routes, named definitions, constants, parser facts
  -> compression (800 tokens per chunk, 5,000 in all) -> prompt -> model
  -> guard (names, NLI per sentence) -> sources by word overlap -> cache, answer
```

| Component | Actual implementation | File (`codeautopsy/`) | Responsibility | Known risks at the baseline |
|---|---|---|---|---|
| Query processing | keyword rules; names by pattern; sample written by the model at temperature 0.4 | `rag/query_processor.py` | type, names, search text | plain words counted as code names; sample differs on every run |
| Follow-ups | rules over earlier questions; earlier answers are never passed on | `rag/followup.py` | make the question complete | "the opposite of it" has no counterpart to search for |
| Search | MiniLM vectors in ChromaDB (approximate index), BM25, exact names, reciprocal rank fusion; reranker off | `rag/retriever.py`, `rag/hybrid_retriever.py`, `chunking/vector_store.py` | find ten chunks | the index of a small repository is built again at every start and once lost the best match |
| Graph expansion | callers and callees up to two steps | `graph/__init__.py`, `rag/retriever.py` | add related functions | order came from a Python set; only the first few were used |
| Exact source | re-reads real lines, resolves names, adds constants and facts | `rag/exact_source.py` | complete and exact evidence | a plain word that is also a function switched constant lookup off |
| Prompt | fixed rules plus code | `prompts/prompt_engine.py` | make the model use only the code | verdict-first rule for every question |
| Model | local, 3 billion parameters | `rag/model_router.py` | read and word the answer | misreads conditions and negations |
| Guard | exact-name check, then NLI per sentence | `rag/faithfulness_guard.py` | flag unsupported statements | weak on code (section 6) |
| Sources | any chunk that shares two identifiers with the answer | `rag/response_formatter.py` | show where the answer comes from | shows what was read, not what proves a sentence |

## 4. Every failed answer

Result at the baseline: **74 right, 10 partial, 8 wrong** (92). "In prompt" says whether the deciding code was there. Cases: A evidence absent, B incomplete, C present and sufficient, D supports only a part, E the reference itself is doubtful. No failure fell in D or E.

| Question | Grade | In prompt | Case | Primary class | Secondary class | What went wrong |
|---|---|---|---|---|---|---|
| ky K1: how many retries by default? | wrong | no | A | Context construction | Reasoning | `retry` is also a function, so the constant `limit: 2` was left out. The answer opened with "No" |
| cachetools C3: which class removes a random item? | wrong | no | A | Retrieval recall | Reasoning | `RRCache` not found; the model named `Cache` |
| ky C3: is the timer cleared? | wrong | yes | C | Reasoning | Verification | model said no; the guard replaced that with a refusal |
| python-dotenv P8: which value wins? | wrong | yes | C | Execution-path reasoning | - | order of two dictionary updates read the wrong way round |
| python-dotenv P9: value when unset without default? | wrong | yes | C | Execution-path reasoning | - | missed `... if default is not None else ""` |
| tenacity P6: does `__exit__` let an exception through? | wrong | yes | C | Reasoning | - | "Yes", then says that it is swallowed |
| go-cache G4: `Get` on an expired item? | wrong | yes | C | Execution-path reasoning | Symbol resolution | said `true` instead of `false`; two classes have a `Get` |
| p-queue K3: does it start automatically? | wrong | yes | C | Reasoning | - | "No", then quotes `autoStart = true` |
| tenacity C2: the opposite of `stop_any`? | partial | no | B | Follow-up handling | Retrieval recall | `stop_all` named, its body missing, so the detail was guessed |
| python-dotenv C2: which function does the opposite? | partial | no | A | Follow-up handling | Retrieval recall | right name, then denies that it exists |
| python-dotenv P5: error when no file is found? | partial | yes | C | Reasoning | - | "Yes" for the case with a flag; the default is no |
| mux G3: status code of the redirect? | partial | yes | C | Reasoning | - | "no specific status code", then gives it |
| mux G6: order of `Walk`? | partial | yes | C | Execution-path reasoning | - | all routes first, then sub-routers: wrong order |
| tenacity P7: what does `reraise` raise? | partial | yes | C | Execution-path reasoning | - | leaves out the `TryAgain` condition |
| path-to-regexp K4: `match` without a match? | partial | yes | C | Reasoning | - | "no specific value", then "returns `false`" |
| go-cache G1: `Add` on an existing key? | partial | yes | C | Reasoning | - | "does not return anything", then names the error |
| p-queue K5: `strict` without an interval? | partial | yes | C | Execution-path reasoning | - | right verdict, reason taken from another check |
| cachetools C1: `pop` on a missing key? | partial | yes | C | Execution-path reasoning | - | gives one of two branches |

Five more answers were right with one wrong detail and are counted as right: mux G2, ky K5, tenacity P5, path-to-regexp K2 and K3.

By primary class: Reasoning 7, Execution-path reasoning 7, Follow-up handling 2, Context construction 1, Retrieval recall 1. All other classes: 0 as a primary cause.

## 5. Search or reasoning?

| Measure (85 answerable questions) | Value |
|---|---|
| Recall@5 of the first search | 70 of 85 |
| Recall@10 | 78 of 85 |
| Mean reciprocal rank | 0.69 |
| All deciding code in the final prompt | 81 of 85 |
| Fully right when the code was in the prompt | 67 of 81 |
| Fully right when it was not | 0 of 4 |

The step from 78 to 81 comes from exact source lookup. "Deciding code" means that a text marker chosen from the source is present. It shows that the line was there, not that every helpful line was.

**Is the context complete?** For 81 questions the line was there. The context was also crowded: 289 of 1,015 chunks were tests, and graph neighbours were often unrelated.

**Duplicate names.** A name that the question gives in full is resolved well. A bare method name that two classes share is not always: in go-cache G4 the text mixes `cache.Get` and `shardedCache.Get`.

**Relations across files.** Few of the 92 questions need several files, and most of those are follow-ups. This set does not show how well longer chains are understood.

## 6. Defects that the traces showed

**6.1 The evidence was not repeatable (high).** `get_neighbors` turned a set into a list. Python orders sets of text differently in every process, and the caller kept only the first ten names. On one set, 18 of 24 questions got other neighbours after a restart. The approximate index lost the best match for mux G4 once, and the invented sample changed on every run. On identical code, 12 of the first 16 answers differed from the saved run. **An earlier difference such as 71 against 73 right was therefore noise.**

**6.2 Verdict first (high).** The rule "for a yes/no question begin with Yes or No" stood in every prompt. The model used it for other questions, and it often gave a verdict before it had looked at the condition. At least eight answers start with a statement that their own next sentence contradicts.

**6.3 Plain words taken for code (medium).** "path", "allowed" and "retry" counted as code names. This started graph expansion without need, and in ky K1 it hid the constant that was asked for.

**6.4 Sources too broad (medium).** All 757 cited places exist, with exact lines. But the median list has ten entries, and 23% of the entries hold the deciding code. It was in the first entry in 59 of 84 answers and anywhere in the list in 81. A source is a place to check, not proof for a sentence. Nothing in the product measures support per claim.

**6.5 The guard hardly tells right from wrong (medium).** Its note "could not be confirmed" stood on 16 of 74 right answers, 3 of 10 partial and 3 of 8 wrong ones. It refused one answer, which was wrong. Its missing-name note never appeared. The NLI model was trained on ordinary sentences, not on code. It costs 1.8 s at the median.

**6.6 The invented sample had no measured use (medium).** Without it the deciding code reached the prompt equally often (81 of 85). It costs about 2 s for each question that uses it.

**6.7 Dead comparisons (low).** Chunk types are stored in lower case, while some code compares them with upper case. The affected labels are never shown. No answer was wrong because of it.

## 7. Follow-up questions

There are 14 follow-up turns after the first question of a conversation. A follow-up gets the earlier **questions**, never the earlier answers, and it searches again. A wrong answer therefore cannot spread. Sources are also new for every turn. The weak spot is a question that points to something never named, such as "the opposite of it": the search text then holds only the known half.

## 8. How far the evaluation can be trusted

- The questions, the expectations and the grades come from the same reviewer (Claude). There was no second reviewer, and grading was not blind.
- 92 questions are few. One answer is about one percentage point, and repeated runs differ by several answers.
- The 92 questions were used to find these defects, so they are development data. They cannot prove an improvement. For that, 54 questions on four other repositories were written and sealed with checksums before any change.
- Most questions name the function they ask about. That made search look better than it is (section 10).
- Most questions ask about one place in the code. Broad "how does the system work" questions are under-represented.
- Evidence markers were added after the baseline run. They measure presence of the code, not quality of the answer.
- Python facts come from a parser and are richer than those for other languages, so results differ by language.
- One route label in the test data was outdated and was corrected with the owner's approval. It belongs to the parser tests and does not touch these numbers.

## 9. Root causes by severity

| Rank | Root cause | Evidence | Can we fix it? |
|---|---|---|---|
| 1 | The 3B model misreads conditions, defaults and negations | 14 of 18 failures had the code in the prompt | partly, with cleaner prompts and context |
| 2 | Evidence differs between runs | 18 of 24 questions got other neighbours | yes |
| 3 | A verdict is asked for before the reasoning | 8 or more answers contradict their opening | yes |
| 4 | Context filled with neighbours and tests | 28% tests; no loss when expansion is cut | partly |
| 5 | A constant or counterpart is not looked up | 4 questions without evidence | one yes, three only with a new kind of search |
| 6 | Sources and guard suggest more proof than they give | sections 6.4 and 6.5 | order of sources yes, guard only with other means |

## 10. Added after the held-out runs

The first fixes raised the development set from 74 to 82 right answers, but did nothing on 54 new questions: 31 right before, 31 after. The failures there had two causes that the development questions had not shown.

**10.1 Refusals of questions that the code does answer (high).** The prompt offered a ready-made sentence, "Insufficient context.", for code that is not about the question. The small model took that offer too often: 8 of 50 answerable questions with the old version and 12 of 50 with the first fixes. For most of them the deciding code was in the prompt.

**10.2 Search is weak without names (high).** To check this, 30 new development questions were written on the nine development repositories, mostly without any code name, such as "how long is a token valid". 25 of them can be answered from the code.

| Deciding code in the prompt | Questions that mostly name code (85) | Questions that mostly describe it (25) |
|---|---|---|
| ten results | 82 | 17 |
| fifteen results, at most two tests | 83 | 22 |

Many developers ask in the second way, above all in a repository that they do not know yet. Both causes led to a second round of experiments (E11 and E12 in the [experiment plan](ANSWER_QUALITY_EXPERIMENT_PLAN.md)) and a second sealed question set.

**10.3 The guard throws away right answers (high).** Section 6.5 looked only at its warnings. When no sentence is confirmed, the guard replaces the whole answer with a refusal. In 517 recorded answers it did so 17 times: 6 of the removed answers were right, 7 partly right and only 4 wrong. Short plain sentences suffer most. "When a receiver raises an exception, that exception will propagate up" was right and was removed, because it repeats no exact name from the code.

**10.4 The model is the main limit (high).** On identical prompts another small local model, `phi4-mini`, gave 87 instead of 79 right answers on the 92 development questions, and 23 instead of 18 on the 30 descriptive ones. It mostly corrected misread conditions and contradictions, the failure classes that lead the table in section 4. A sealed set later confirmed the direction: 30 against 24 of 45.
