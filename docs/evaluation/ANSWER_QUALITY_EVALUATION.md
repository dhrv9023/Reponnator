# Answer quality evaluation

Date: 2026-12-25. Model: `qwen2.5:3b` (Q4_K_M) in Ollama, context 8,192 tokens. Default retrieval and checking settings; nothing was tuned on these questions.

## Method

- **29 new questions** in 23 conversations about five repositories at fixed commits: microblog, itsdangerous, healthchecks, nanoGPT (Python) and gorilla/mux (Go). They do not overlap with the 32 questions of the earlier evaluation or with any protected dataset.
- **Written first.** Each question got its expected answer and source lines from reading the code. The two files were then hashed, and the set was run once on the final answering code.
- **Kinds:** functions, classes, routes, configuration, numbers, flows across several files, names that are easy to confuse, follow-ups, a change of subject, and four questions the code cannot answer (one names a method that does not exist).
- **Judging.** Every answer was split into single statements and each was compared with the source.

> **The reviewer was the AI that made the changes, not a person.** These are not human-verified labels. The set is small: read the numbers as counts, not as an accuracy rate.

## Results

Three different things were measured. They must not be merged into one score.

| Question | Result |
|---|---|
| **Citation integrity:** does the cited file and line range exist at the analysed commit? | 121 of 121 citations |
| **Evidence:** was the expected code found, and shown to the reader? | found for 24 of 25 answerable questions, cited for 23 |
| **Correctness of the main answer** | 20 correct, 4 partly correct, 1 wrong, of 25 |
| **Refusing** what the code cannot answer | 4 of 4 |
| **Refusing** what it can answer | 0 of 25 |

**Single statements (144):**

| Correct | Partly correct | Incorrect | Not supported by the code |
|---|---|---|---|
| 116 | 8 | 17 | 3 |

12 of the 25 answers contain at least one incorrect or unsupported statement, including 8 whose main answer is right.

**Completeness.** Some right answers leave out something important. The comparison of two token functions did not say that one looks in the database and the other decodes a JWT.

## What went wrong

| Question | Error |
|---|---|
| Does `CORSMethodMiddleware` work for routes without OPTIONS? | **Wrong.** Said yes; the function's own comment says no. The answer carried a caution |
| What does `CORSMethodMiddleware` do? | Said OPTIONS is left out of the header. It is the condition for setting it |
| What does the pause API view do? | Mixed in two steps of another view with the same name, and named the wrong function. No caution |
| What does it return if already paused? | Right content, but invented "409 Conflict". No caution |
| What happens when the method does not match? | Search found the tests, not the router code; the default case is missing |
| What does `status` check? | Right, but it invented the URL configuration (caution shown), and the function itself is missing from the sources |
| Several others | A wrong detail beside a right answer, such as "a link to download" for an attachment |

## The automatic check, in both directions

The guard compares statements with the code and adds a caution. It does not correct answers.

| | Caution shown | No caution |
|---|---|---|
| Answer contains an error (12) | 5 | 7 |
| Answer contains no error (13) | 3 | 10 |

So **an answer without a caution can still be wrong**, and one with a caution can be right.

A second test used 46 prepared statements (the pairs from the earlier evaluation). No true statement was removed (0 of 26). 13 of 14 false ones were not confirmed. All 6 about things absent from the code were withheld. However, 13 of the 26 true statements were not confirmed either.

## Known problem types

| Type | Now |
|---|---|
| Wrong route path | Both route questions were right. One URL was invented and flagged |
| Right citation, wrong reading | **Still happens** (the CORS answers) |
| True sentence deleted by the guard | Did not happen: 0 of 26 |
| Class confused with its neighbour | Fixed. Search returned a class's summary, which has no code; the class's own lines are now added. `EmailBackend` and the new `ProfileBackend` question are right |
| Two functions of the same name in different files | **Still happens** (the pause view) |
| Follow-up needs the earlier question | 3 of 5 right, 1 partly, 1 wrong. After a change of subject, 1 of 1 right |
| Conversation leaking into another repository | Not seen; tested in the browser and in `test_qa_conversation.py` |

## Earlier questions, repeated

The 32 older questions were run again to look for regressions. They helped to develop the system, so they are not independent evidence. All 4 unanswerable ones were refused. Of 28 others, 26 main answers were right, one was partly right (where a token is validated) and one wrong (the default grace time, with a caution).

## Not covered

One model, one machine, one run, English only. No cloud model. No second reviewer. Repeated runs can differ, because the model writes a sample text for the search.
