# Answer quality: experiment plan

Date: 2026-12-26. Why each experiment exists: [ANSWER_CORRECTNESS_FORENSIC_AUDIT.md](ANSWER_CORRECTNESS_FORENSIC_AUDIT.md). Full numbers: [ANSWER_QUALITY_RESULTS.md](ANSWER_QUALITY_RESULTS.md).

## 1. Rules

1. One change at a time, on the same questions, against the variant before it.
2. Cheap test first. Most changes are judged on the **prompt** alone (does the deciding code arrive?), without the model.
3. The model runs at temperature 0. Its answers can still differ slightly between runs, so a difference of one to three answers is treated as noise.
4. All changed answers are read and graded by hand against the source. Contradiction = partial.
5. A held-out set is sealed with checksums before its run, and run once per configuration. The rule for keeping a change is written down before the run. Afterwards the set counts as used.

## 2. Data

| Split | Questions | Repositories | Use |
|---|---|---|---|
| Development | 92 | mux, cxxopts, tenacity, go-cache, path-to-regexp, ky, p-queue, python-dotenv, cachetools | find causes, compare variants |
| Descriptive development | 30 (5 about things that do not exist) | the same nine | questions that mostly name no code; written after held out 1 |
| Held out 1 | 54 (4) | fastapi-realworld-example-app, node-express-realworld-example-app, pyjwt, httprouter | test of E1 to E7b |
| Held out 2 | 45 (3) | express session, cachelib, robfig/cron | test of E11 and E12 |
| Held out 3 | 45 (3) | blinker, jshttp/cookie, gorilla/sessions | test of E10 |
| Held out 4 | 45 (3) | python-slugify, p-retry, gorilla/handlers | final test of everything |

A separate validation split was planned, but the development questions had all been read during the forensic work, so none of them counts as unseen. Only held-out results speak about new repositories. One set was planned. Three more became necessary, because each result showed a new cause, and a set that has guided a decision can no longer test it. Held out 4 was declared the last one before it was run.

## 3. Metrics

| Question | Metric |
|---|---|
| Is the code found? | Recall@5, Recall@10, mean reciprocal rank |
| Does the model get it? | deciding code in the final prompt |
| Is the answer right? | right, partial, wrong; false answers about things that do not exist; refusals of answerable questions |
| Do sources help? | cited lines exist; deciding code first, in the first three, anywhere; share of listed sources that hold it |
| What does it cost? | median and p95 time per step, prompt size |

**Keep** a change when its target improves and no other metric gets worse beyond noise. Also keep it when it removes cost or randomness at equal quality. **Revise** when the idea works but a side effect shows. **Reject** otherwise.

## 4. Experiments

| ID | Observed failure | Hypothesis | Proposed change | Target metric | Regression metric | Dataset | Expected risk | Result | Decision |
|---|---|---|---|---|---|---|---|---|---|
| E1 | other evidence after each restart | set order decides which neighbours are used | nearest first, fixed order | identical prompts across processes | code in prompt | dev | low | with E2: 30 of 30 prompts identical (before: 6 of 24 kept their neighbours); code in prompt 81 of 85, unchanged | keep |
| E2 | best match lost once (mux G4) | approximate index is unreliable for small collections | compare all vectors up to 20,000 chunks | same as E1 | search time | dev | memory for vectors | same as E1 | keep |
| E3 | 2 s before each search; text differs per run | the invented sample adds nothing here | switch it off | time, repeatability | code in prompt | dev | broad questions might need it | 81 of 85 with and without | keep off |
| E4 | unrelated functions in the prompt | plain words trigger expansion | count only names written like code | chunks in prompt | code in prompt | dev | a real multi-place question gets less | with E3: 1,048 to 743 chunks, code in prompt unchanged | keep |
| E5 | verdict that the answer then contradicts | the yes/no rule leaks into other questions | give the rule only for yes/no questions | right answers | yes/no questions | dev | low | 80 to 82 right, 6 to 4 wrong | keep |
| E6 | ky K1: default value missing | a plain word that is a function blocks constant lookup | allow the lookup when no name is written like code | code in prompt | other prompts | dev | unrelated constants | 82 of 85, but ky C2 and C3 got an unrelated constant | revise |
| E6b | as E6 | only questions about a setting need it | as E6, only for "default", "how many", "limit" and similar | as E6 | as E6 | dev | low | 82 of 85, no other prompt harmed | keep |
| E7 | ten sources, deciding code often low | word overlap finds it better than search rank | order by shared telling words, show five | code in first source | code in any source | dev | loses a source | first 56, any 78 of 85; before 57 and 82 | revise |
| E7b | as E7 | the two orders make different mistakes | combine both ranks, show five | as E7 | as E7 | dev | low | first 66, first three 79, any 82 of 85 | keep |
| E8 | model overlooks the deciding line | copying it first helps | write the lines, then the answer | right answers | format, time | dev | longer output | tags in answers, invented code, right answers turned wrong | reject |
| E9 | crowded prompt | tests push out implementation | at most two test chunks | right answers | code in prompt | part of dev | tests hold some answers | code in prompt unchanged (27 of 28); most of the gain came from E4 already | not pursued |
| E10 | 14 of 18 failures with the code present | the model is the limit | same prompts, other local models | right answers | time, memory | dev | too slow for 4 GB | `granite4:3b`: at least 12 wrong, says "Yes" too often, invents code. `phi4-mini`: 87 instead of 79 right on dev. **First rule missed:** 3 more on held out 3 were required, it got 1 more. Second rule, written after that and before held out 4: 5 more on held out 3 and 4 together, counted with E13. It got 8 more, 6 of them on held out 4. `qwen2.5:7b`: not run, it needs 4.7 GB and about 1 GB of memory was free | recommend `phi4-mini`, reject `granite4:3b` |
| E11 | held out 1: 12 of 50 answerable questions refused | a ready-made refusal in the prompt is an easy way out | name no refusal; absence is said about the thing asked for | right answers, refusals | invented answers | descriptive, dev | more inventions | descriptive 14 to 16 right; none invented | keep |
| E12 | descriptive questions: code in only 17 of 25 prompts | descriptions find their code later in the list, tests push it out | fifteen results and at most two tests when no code is named | code in prompt | right answers, prompt size | descriptive, dev | crowded prompt | 22 of 25 in the prompt; with E11 18 right. Dev 82 to 79 right. Held out 2: 26 against 24 | keep |
| E13 | right answers replaced by a refusal | silence of the NLI model is no evidence against an answer | show the answer with a warning when nothing in it is invented and the code is about the subject | right answers shown | wrong answers shown, inventions | 517 recorded answers | wrong answers become visible, with a warning | 15 of 17 shown again: 5 right, 7 partial, 3 wrong | keep |

## 5. Complexity

| Change | Size | New dependency | Can be undone by |
|---|---|---|---|
| E1, E2 | about 60 lines, 3 files | none | one function each |
| E3 | one setting | none | `HYDE_ENABLED` in `config.py` |
| E4, E5, E6b | a few lines each | none | one condition each |
| E7b | about 25 lines | none | one function |
| E10 | one setting | none; the model is a separate download of 2.5 GB | `OLLAMA_MODEL` |
| E11 | one prompt text | none | one constant |
| E12 | about 25 lines | none | one function |
| E13 | two conditions | none | one function |

## 6. Not planned, and why

- **Fine-tuning, knowledge graphs, agents, a second search pipeline or a new vector database.** Search already delivers the deciding code for most questions, so these would work on the smaller part of the problem.
- **A second model as judge.** It would run on the same small hardware and make each answer slower. The present guard already shows how weak an automatic check on code can be.
- **Tuning thresholds of the guard.** Its scores hardly separate right from wrong answers, so another threshold only moves the errors.
