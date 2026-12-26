# Answer quality: results

Date: 2026-12-26. Causes: [ANSWER_CORRECTNESS_FORENSIC_AUDIT.md](ANSWER_CORRECTNESS_FORENSIC_AUDIT.md). Method and the reason for each experiment: [ANSWER_QUALITY_EXPERIMENT_PLAN.md](ANSWER_QUALITY_EXPERIMENT_PLAN.md).

## 1. The result in short

**The code changes did not make answers about new repositories more often right. The other local model did.**

- With `qwen2.5:3b`, the new code gives 81 fully right answers where the old code gave 80, on 144 new questions.
- With `phi4-mini` on the final code, 30 of 45 new questions are fully right. The original project reached 26 on the same questions, the final code with `qwen2.5:3b` 24.
- About one new question in three still gets a partly or completely wrong answer.

The code changes did bring other things: repeatable evidence, half as long source lists, and no wait of several seconds before some searches.

## 2. Versions

| Name | Content |
|---|---|
| Baseline | the project before this work (answer version 5) |
| Version 6 | E1 to E7b: repeatable evidence, no invented sample, fewer unneeded neighbours, yes/no rule only for yes/no questions, constants for setting questions, five sorted sources |
| Version 7 | plus E11 and E12: no ready-made refusal, and a wider search with few tests when a question names no code |
| **Version 8 (final)** | plus E13: the guard shows an unconfirmed answer with a warning instead of replacing it, as long as nothing in it is invented |

## 3. Right / partial / wrong

| Set | Questions | Baseline | Version 6 | Version 7 | Version 8 | Version 8, `phi4-mini` |
|---|---|---|---|---|---|---|
| Development | 92 | 74 / 10 / 8 | 82 / 6 / 4 | 79 / 8 / 5 | as version 7 | 87 / 3 / 2 (a) |
| Descriptive development questions | 30 | - | 14 / 5 / 11 (a) | 18 / 5 / 7 (a) | - | 23 / 2 / 5 (a) |
| Held out 1 | 54 | 31 / 8 / 15 | 31 / 6 / 17 | - | - | - |
| Held out 2 | 45 | 23 / 9 / 13 | 24 / 8 / 13 | 26 / 8 / 11 | 26 / 10 / 9 (b) | 31 / 5 / 9 (a) |
| Held out 3 | 45 | - | - | 23 / 7 / 15 | 25 / 7 / 13 (b) | 27 / 8 / 10 (b) |
| **Held out 4** | **45** | **26 / 6 / 13** | - | - | **24 / 9 / 12** | **30 / 4 / 11** |

All columns except the last use `qwen2.5:3b`.

(a) The model answered the saved prompts of version 7 (version 6 where the column says so). The guard did not run.
(b) Calculated. Version 7 was run, and the new guard rule was then applied to the same saved answers. This rule was found on these answers, so (b) is not an unseen result. As measured, `phi4-mini` had 24 / 6 / 15 on held out 3.

How to read it:

- **Only held out 4 is a clean test of the final version.** It was sealed before its run, and no answer code was changed afterwards.
- Each held-out set was sealed with checksums, run once per configuration, and then used to decide the next step. After that it no longer counts as unseen.
- The sum "80 and 81 of 144" takes held out 1, 2 and 4: 31 + 23 + 26 against 31 (version 6) + 26 (version 8, calculated) + 24.
- The rule for the model was written down before held out 4: at least 5 more right answers than `qwen2.5:3b` on held out 3 and 4 together, and no more invented answers. It got 57 against 49.
- That was the **second** rule. The first one asked for 3 more on held out 3 alone, and `phi4-mini` got only 1 more (24 against 23, as measured). The second rule counts held out 3 again, with the calculated values of (b). The part that is new and clean is held out 4: 30 against 24.
- 45 questions are few. A difference of a few answers can be chance.
- The development set always looked better than reality: 79 to 87 of 92 there, 24 to 31 of 45 on new repositories.

### Other rates on held out 4

| | Baseline | Version 8, `qwen2.5:3b` | Version 8, `phi4-mini` |
|---|---|---|---|
| Fully right, answerable questions only | 24 of 42 | 22 of 42 | 28 of 42 |
| Right when all deciding code was in the prompt | 22 of 37 | 22 of 40 | 27 of 40 |
| Refused although answerable | 6 of 42 | 6 of 42 | 3 of 42 |
| Invented an answer to an unanswerable question | 1 of 3 | 1 of 3 | 1 of 3 |
| Follow-up turns right | 3 of 6 | 2 of 6 | 4 of 6 |

The invented answer is the same question in all three: p-retry T11 asks for a log file that does not exist, and a test file is named.

## 4. Search, sources and time

| | Development: baseline | Development: v7 | Held out 4: baseline | Held out 4: v8, `qwen2.5:3b` | Held out 4: v8, `phi4-mini` |
|---|---|---|---|---|---|
| Recall@5 | 70 of 85 | 73 of 85 | 36 of 42 | 38 of 42 | 38 of 42 |
| Recall@10 | 78 of 85 | 79 of 85 | 39 of 42 | 40 of 42 | 40 of 42 |
| Mean reciprocal rank | 0.69 | 0.70 | 0.55 | 0.57 | 0.57 |
| All deciding code in the prompt | 81 of 85 | 83 of 85 | 37 of 42 | 40 of 42 | 40 of 42 |
| Deciding code among the sources | 81 of 85 | 82 of 85 | 35 of 42 | 35 of 42 | 32 of 42 |
| It is the first source | 59 of 85 | 70 of 85 | 20 of 42 | 20 of 42 | 22 of 42 |
| Sources listed, median | 10 | 5 | 9 | 5 | 5 |
| Time per answer, median / p95 | 6.1 / 11.6 s | 4.4 / 9.3 s | 8.3 / 16.3 s | 6.4 / 10.8 s | 6.9 / 19.9 s |
| Query processing, p95 | 3.4 s | 0.0 s | 5.4 s | 0.0 s | 0.0 s |
| Search, median / p95 | 0.06 / 0.19 s | 0.03 / 0.23 s | 0.05 / 0.22 s | 0.03 / 0.23 s | 0.03 / 0.44 s |
| Model, median / p95 | 2.2 / 3.6 s | 1.8 / 4.0 s | 2.6 / 5.9 s | 2.5 / 5.3 s | 4.7 / 9.7 s |
| Guard, median / p95 | 1.8 / 5.6 s | 2.2 / 6.8 s | 3.7 / 10.5 s | 3.4 / 7.0 s | 2.0 / 9.6 s |
| Prompt size, median | 2,398 tokens | 2,031 | 2,358 | 2,134 | 2,134 |

- The better order of sources seen in development (59 to 70) did **not** appear on held out 4. On held out 2 it did (19 to 29 of 42).
- On held out 2 version 7 lost the deciding code for two more questions than the baseline (36 against 38 of 42 prompts). On held out 4 it gained three. Search changes help on some repositories and cost on others.
- `phi4-mini` takes 4.2 GB with this context size. On the 4 GB test GPU about half of it ran on the processor, which explains the slow p95.
- Times were measured while the owner's other programs were running. Prompt sizes are estimated from the number of characters.
- Whether each single sentence is proven by its source was **not** measured.

## 5. Does the guard help?

| Version 7, `qwen2.5:3b` | Right | Partial | Wrong |
|---|---|---|---|
| Development: answers with a warning | 29 of 79 | 1 of 8 | 1 of 5 |
| Held out 2: answers with a warning or replaced | 8 of 26 | 4 of 8 | 7 of 11 |

On the development set a warning says nothing about correctness, on new repositories a little.

In 652 recorded answers the guard replaced 23 with a refusal. Judged by the text it removed, **10 were right, 7 partly right and 6 wrong**. The rule of version 8 shows 15 of the first 17 again, with a warning. It still removed 4 right answers on held out 4. Handlers L3 (both models) and L7 name status 200 or 500, while the code says `http.StatusOK`, so the number counted as invented. In p-retry T10 the project's own name counted as invented.

## 6. What was changed

| Change | Files in `codeautopsy/` |
|---|---|
| Neighbours nearest first, in a fixed order | `graph/__init__.py`, `graph/code_knowledge_graph.py` |
| Exact comparison of all vectors up to 20,000 | `chunking/vector_store.py` |
| Invented sample off; plain words no longer start graph expansion | `config.py`, `rag/query_processor.py` |
| Constants for questions about settings; answer version 8 | `rag/rag_pipeline.py` |
| Five sources, ordered by two rankings | `rag/response_formatter.py` |
| Yes/no rule only where it fits; no ready-made refusal | `prompts/prompt_engine.py` |
| Fifteen results and at most two tests when no code is named | `rag/hybrid_retriever.py` |
| Unconfirmed but not invented answers are shown with a warning | `rag/faithfulness_guard.py` |
| A bare "Not shown." counts as "not enough evidence" | `api/routers/qa.py` |
| Recommended local model | `.env.example` and the README; no code |
| Regression tests | `tests/test_answer_correctness.py`, one assertion in `tests/test_code_facts.py` |

Rejected: copying the deciding lines first (E8) and `granite4:3b` (E10). Reasons are in the plan.

**Tests:** 1,427 passed, 0 failed, 0 skipped (whole backend suite, version 8, Windows).

## 7. Corrected test label

| | |
|---|---|
| File | `codeautopsy/tests/evidence_fixtures.py` |
| Route | `GET /users/` in `ex/routes/users.js` |
| Old value | `ctrl.list` |
| New value | `ex/controllers.js::list` |
| Reason | the parser now resolves the imported handler to its definition; the old label described the earlier, less exact output |
| Approved | by the project owner, 2026-12-26. The old value is kept in a comment beside the label |

It belongs to the parser tests and changes none of the numbers above. No question, expectation or earlier result was changed.

## 8. How the grading was done

Everything was graded by hand by the same reviewer who wrote the questions and the changes (Claude). An answer that contradicts itself is partial. One wrong side detail in an otherwise right answer still counts as right. Held out 2, 3 and 4 and the first two columns of the descriptive questions were graded blind, in random order. The other `phi4-mini` columns were not blind, and its short style is recognisable anyway. There was no second reviewer.

## 9. Every question

### 9.1 Held out 4

**handlers**

| ID | Question | Baseline | Version 8 | Version 8, phi4-mini |
|---|---|---|---|---|
| L1 | Which status does ContentTypeHandler return for an unsupported content type? | **wrong** | right | right |
| L2 | Which request methods does ContentTypeHandler check? | right | right | right |
| L3 | What does MethodHandler answer to an OPTIONS request that has no own handler? | **wrong** | **wrong** | **wrong** |
| L4 | What does CanonicalHost do when the domain cannot be parsed? | right | partial | right |
| L5 | What is the largest value MaxAge accepts? | right | right | right |
| L6 | Which compression is chosen when the level is invalid? | **wrong** | partial | right |
| L7 | What does the client get when a handler panics? | **wrong** | partial | **wrong** |
| L8 | Which header is used first to find the address of the client? | right | right | right |
| L9 | Can a GET request be turned into a DELETE by a header? | partial | partial | **wrong** |
| L10 | Which origins are allowed when nothing is configured? | **wrong** | right | **wrong** |
| L11 | How does the package limit the number of requests per minute? | right | right | right |
| L12 | Is the stack trace printed after a crash by default? | right | right | right |
| C1 | What does IgnoreOptions do? | partial | partial | partial |
| C2 | Which status do OPTIONS requests get without it? | **wrong** | **wrong** | **wrong** |
| C3 | How can that status be changed? | **wrong** | **wrong** | **wrong** |

**p-retry**

| ID | Question | Baseline | Version 8 | Version 8, phi4-mini |
|---|---|---|---|---|
| T1 | How many retries does pRetry make by default? | right | right | right |
| T2 | What does pRetry throw when the forever option is given? | right | right | right |
| T3 | What happens when the function throws something that is not an error? | right | **wrong** | **wrong** |
| T4 | Is a TypeError retried? | partial | right | right |
| T5 | What does calculateDelay return when minTimeout is 0? | right | right | right |
| T6 | What is the longest possible delay between two attempts? | **wrong** | **wrong** | **wrong** |
| T7 | How much longer does each wait get by default? | right | partial | **wrong** |
| T8 | What happens to a running wait when the signal is aborted? | **wrong** | **wrong** | partial |
| T9 | Can a negative number of retries be given? | right | right | right |
| T10 | What does a factor of 0 do? | right | **wrong** | right |
| T11 | In which file are failed attempts logged? | **wrong** | **wrong** | **wrong** |
| T12 | Which error does the caller get after an AbortError was thrown inside the function? | partial | partial | **wrong** |
| C1 | What does makeRetriable return? | right | right | right |
| C2 | Which arguments does the returned function pass on? | **wrong** | **wrong** | right |
| C3 | What is the first waiting time by default? | right | **wrong** | right |

**python-slugify**

| ID | Question | Baseline | Version 8 | Version 8, phi4-mini |
|---|---|---|---|---|
| U1 | Which algorithm does slugify use by default? | right | right | right |
| U2 | What does slugify raise for an unknown algorithm? | right | right | right |
| U3 | Is the result shortened by default? | right | **wrong** | right |
| U4 | What does the modern algorithm do when max_length is True? | **wrong** | right | right |
| U5 | How are bytes turned into text? | right | right | right |
| U6 | Which library converts foreign letters when backend is auto and Unidecode is not installed? | right | partial | right |
| U7 | Does the command line tool accept a text argument together with --stdin? | right | right | right |
| U8 | What does replacement_stage control? | right | right | partial |
| U9 | What happens to commas between digits? | **wrong** | **wrong** | right |
| U10 | What does the command line tool do when the user presses Ctrl+C? | partial | partial | partial |
| U11 | How are generated slugs stored in a database? | right | right | right |
| U12 | What does add_uppercase_char do? | partial | right | right |
| C1 | What is the default separator of slugify? | right | right | right |
| C2 | Are the letters made lower case by default? | right | right | right |
| C3 | And are Unicode characters kept? | right | right | right |

L11, T11 and U11 ask about things that do not exist.

### 9.2 Held out 3

**sessions**

| ID | Question | Version 7 | Version 8 (b) | Version 7, phi4-mini | Version 8, phi4-mini (b) |
|---|---|---|---|---|---|
| G1 | How long does a CookieStore session last by default? | right | right | right | right |
| G2 | Which directory does NewFilesystemStore use when the path is empty? | right | right | right | right |
| G3 | What does Registry.Get return for an invalid cookie name? | right | right | right | right |
| G4 | What does Flashes do with the messages it returns? | partial | partial | **wrong** | **wrong** |
| G5 | What does FilesystemStore.Save do when MaxAge is zero or less? | right | right | partial | partial |
| G6 | What text does MultiError give for three errors? | **wrong** | **wrong** | **wrong** | **wrong** |
| G7 | Is the secure flag set by default for sessions stored in cookies? | **wrong** | **wrong** | partial | partial |
| G8 | How is a session deleted right away in the browser? | partial | partial | **wrong** | **wrong** |
| G9 | Which permissions do session files get? | **wrong** | **wrong** | **wrong** | **wrong** |
| G10 | Does saving stop at the first session that fails? | partial | partial | right | right |
| G11 | How are sessions stored in Redis? | right | right | right | right |
| G12 | Is the session data read twice when the same session is asked for twice in one request? | right | right | right | right |
| C1 | What does CookieStore.New return when the cookie cannot be decoded? | partial | partial | partial | partial |
| C2 | Is IsNew true then? | **wrong** | **wrong** | right | right |
| C3 | How does Get differ from it? | **wrong** | **wrong** | **wrong** | **wrong** |

**cookie**

| ID | Question | Version 7 | Version 8 (b) | Version 7, phi4-mini | Version 8, phi4-mini (b) |
|---|---|---|---|---|---|
| K1 | What does parseCookie do when the same name appears twice? | right | right | **wrong** | **wrong** |
| K2 | What does stringifyCookie do with a value that is undefined? | right | right | **wrong** | right |
| K3 | What does stringifySetCookie throw when maxAge is not an integer? | right | right | right | right |
| K4 | Which SameSite value is written when sameSite is true? | **wrong** | **wrong** | **wrong** | **wrong** |
| K5 | Which years are allowed for expires? | **wrong** | **wrong** | right | right |
| K6 | What does parseSetCookie do with a max-age that is not a number? | **wrong** | **wrong** | **wrong** | **wrong** |
| K7 | What name does parseSetCookie give a string without an equals sign? | right | right | **wrong** | **wrong** |
| K8 | What happens when a value cannot be decoded? | right | right | **wrong** | right |
| K9 | Is an unknown priority accepted when a cookie is written? | **wrong** | right | right | right |
| K10 | Are attribute names read regardless of upper and lower case? | **wrong** | **wrong** | right | right |
| K11 | How are cookies signed with a secret? | right | right | right | right |
| K12 | Is a value checked for bad characters when the built-in encoder is used? | partial | partial | **wrong** | partial |
| C1 | What does stringifySetCookie do when the domain is not valid? | right | right | right | right |
| C2 | And the path? | **wrong** | **wrong** | right | right |
| C3 | Which characters may the path not contain? | partial | partial | **wrong** | partial |

**blinker**

| ID | Question | Version 7 | Version 8 (b) | Version 7, phi4-mini | Version 8, phi4-mini (b) |
|---|---|---|---|---|---|
| B1 | What does Signal.send return? | right | right | right | right |
| B2 | What does Signal.send do while the signal is muted? | right | right | right | right |
| B3 | What happens when send meets a coroutine receiver and no _async_wrapper is given? | right | right | partial | partial |
| B4 | Does connect hold a strong reference to the receiver by default? | right | right | right | right |
| B5 | Is the weak option on by default in connect_via? | right | right | partial | partial |
| B6 | What happens when a receiver raises an exception? | **wrong** | right | **wrong** | right |
| B7 | In which order are the receivers called? | right | right | right | right |
| B8 | What happens to a listener that is garbage collected? | right | right | right | right |
| B9 | Do two requests for a signal with the same name give the same object? | partial | partial | right | right |
| B10 | How are two methods of different objects told apart? | **wrong** | **wrong** | partial | partial |
| B11 | How are signals sent to another machine? | right | right | right | right |
| B12 | What does has_receivers_for return for a sender when a receiver is connected to ANY? | right | right | right | right |
| C1 | What does Signal.disconnect do when no sender is given? | right | right | right | right |
| C2 | And when a sender is given? | **wrong** | **wrong** | right | right |
| C3 | Which signal is sent afterwards? | **wrong** | **wrong** | **wrong** | **wrong** |

G11, K11 and B11 ask about things that do not exist.

### 9.3 Held out 2

**session**

| ID | Question | Baseline | Version 6 | Version 7 | Version 8 (b) | phi4-mini (a) |
|---|---|---|---|---|---|---|
| S1 | What is the default name of the session cookie? | **wrong** | **wrong** | right | right | right |
| S2 | What happens when genid is not a function? | right | right | right | right | right |
| S3 | Which values does the unset option accept? | right | right | right | right | right |
| S4 | What does the middleware do while the store is disconnected? | right | partial | partial | partial | right |
| S5 | What does MemoryStore do with an expired session when it is read? | partial | partial | right | right | right |
| S6 | Which secret signs the cookie when several secrets are given? | **wrong** | **wrong** | **wrong** | partial | **wrong** |
| S7 | What happens when no secret is configured? | **wrong** | **wrong** | partial | partial | right |
| S8 | Is a secure cookie sent over plain HTTP? | right | right | right | right | right |
| S9 | Can sessions be kept in memory in production? | partial | partial | **wrong** | partial | partial |
| S10 | Are requests outside the cookie path given a session? | partial | right | partial | partial | right |
| S11 | How long is the lock on a session held while two requests run at the same time? | right | right | right | right | right |
| S12 | Which value does sameSite get when it is set to auto and the connection is not secure? | right | right | right | right | right |
| C1 | What does the touch method of MemoryStore do? | **wrong** | right | **wrong** | **wrong** | right |
| C2 | What if the session does not exist? | right | **wrong** | **wrong** | **wrong** | **wrong** |
| C3 | And what does its clear method do? | right | right | right | right | right |

**cachelib**

| ID | Question | Baseline | Version 6 | Version 7 | Version 8 (b) | phi4-mini (a) |
|---|---|---|---|---|---|---|
| A1 | How many items does SimpleCache hold by default before it deletes some? | right | right | right | right | right |
| A2 | What does SimpleCache.add return when the key already exists and is still valid? | right | right | right | right | right |
| A3 | What does a threshold of 0 mean for FileSystemCache? | right | right | right | right | right |
| A4 | What does FileSystemCache.delete return when the file does not exist? | **wrong** | right | right | right | right |
| A5 | What does FileSystemCache raise when the key is not a string? | partial | right | right | right | right |
| A6 | Is SimpleCache safe to use from several threads? | right | right | right | right | right |
| A7 | How long is a value kept when no time is given? | **wrong** | **wrong** | **wrong** | **wrong** | **wrong** |
| A8 | Which entries are removed first when there are too many? | partial | partial | partial | partial | partial |
| A9 | How is the name of a cache file built from the key? | partial | partial | partial | partial | partial |
| A10 | What happens when another process blocks a cache file on Windows? | **wrong** | **wrong** | right | right | right |
| A11 | How are cached values encrypted? | right | right | right | right | right |
| A12 | Which permissions do cache files get on Linux? | **wrong** | **wrong** | **wrong** | **wrong** | **wrong** |
| C1 | What does SimpleCache.get return when the entry has expired? | right | right | right | right | right |
| C2 | Does it delete the entry then? | right | right | right | right | right |
| C3 | Which method removes expired entries? | right | right | right | right | right |

**cron**

| ID | Question | Baseline | Version 6 | Version 7 | Version 8 (b) | phi4-mini (a) |
|---|---|---|---|---|---|---|
| R1 | What does SkipIfStillRunning do when the previous run has not finished? | right | partial | partial | partial | right |
| R2 | What does Every do with a duration below one second? | right | right | right | right | right |
| R3 | What does Stop return? | partial | partial | partial | partial | partial |
| R4 | What does Entry return when the id is not found? | right | right | right | right | right |
| R5 | When does DelayIfStillRunning log the delay? | right | right | right | right | right |
| R6 | What does Parse return for an empty spec? | right | right | right | right | right |
| R7 | In which time zone are schedules read if nothing is set? | **wrong** | **wrong** | **wrong** | **wrong** | right |
| R8 | Does the standard format include seconds? | partial | **wrong** | **wrong** | **wrong** | **wrong** |
| R9 | Are crashes in a job caught by default? | **wrong** | **wrong** | **wrong** | **wrong** | **wrong** |
| R10 | Can a job be added while the scheduler is running? | **wrong** | **wrong** | right | right | **wrong** |
| R11 | Where are missed runs saved so that they run after a restart? | right | right | right | right | right |
| R12 | Can a single schedule use its own time zone? | partial | partial | partial | partial | partial |
| C1 | What does Cron.Start do when it is already running? | right | right | right | right | right |
| C2 | And Run? | **wrong** | **wrong** | **wrong** | **wrong** | **wrong** |
| C3 | What is the difference between the two? | **wrong** | **wrong** | **wrong** | **wrong** | **wrong** |

S11, A11 and R11 ask about things that do not exist.

### 9.4 Held out 1

**node-express-realworld-example-app**

| ID | Question | Baseline | Version 6 |
|---|---|---|---|
| E1 | Which handler function serves POST /api/users/login? | **wrong** | **wrong** |
| E2 | How long is a generated token valid? | right | **wrong** |
| E3 | What does deleteArticle do when the user is not the author? | partial | partial |
| E4 | Which authorization schemes does the API accept in the Authorization header? | right | right |
| E5 | How many tags does getTags return at most? | right | right |
| E6 | Which response does a request with missing credentials get? | **wrong** | **wrong** |
| E7 | What does login throw when the password does not match? | partial | partial |
| E8 | Does updateUser check whether the new email is already taken? | right | right |
| E9 | What does getTokenFromHeaders return when there is no Authorization header? | right | right |
| E10 | What does updateArticle do when the article does not exist? | partial | partial |
| E11 | What is the following field of a profile when the requester is not logged in? | **wrong** | **wrong** |
| E12 | Which Redis settings does the app use for caching? | right | right |
| C1 | What does createArticle do when the title is missing? | right | right |
| C2 | How does it build the slug? | right | right |
| C3 | What if that slug already exists? | right | right |

**pyjwt**

| ID | Question | Baseline | Version 6 |
|---|---|---|---|
| J1 | Which algorithm does PyJWS.encode use when no algorithm is given and the key is a plain string? | **wrong** | **wrong** |
| J2 | Which algorithm does PyJWS.encode use when algorithm is explicitly None and the key is a string? | **wrong** | **wrong** |
| J3 | What does PyJWT.encode raise when the payload is not a dict? | right | right |
| J4 | Is a token accepted when exp equals the current time and leeway is 0? | right | **wrong** |
| J5 | What happens when a token has an aud claim but decode is called without audience? | **wrong** | **wrong** |
| J6 | Which claims are still verified by default when verify_signature is False? | **wrong** | **wrong** |
| J7 | How long does PyJWKClient cache the JWK set by default? | right | right |
| J8 | What does PyJWKClient do when the kid is not found in the cached key set? | right | right |
| J9 | Does a failed fetch clear the cached JWK set? | **wrong** | right |
| J10 | What does _validate_iss do when no issuer is passed? | right | right |
| J11 | What does register_algorithm raise when the algorithm id already exists? | right | right |
| J12 | How does PyJWT store revoked tokens? | right | right |
| C1 | What does PyJWS.decode return? | **wrong** | **wrong** |
| C2 | How does decode_complete differ from it? | **wrong** | partial |
| C3 | What does it raise when no algorithms are given? | right | right |

**httprouter**

| ID | Question | Baseline | Version 6 |
|---|---|---|---|
| H1 | Which status code does the router use to redirect a POST request with a wrong trailing slash? | **wrong** | **wrong** |
| H2 | What does Params.ByName return when the parameter does not exist? | right | right |
| H3 | What happens when Handle is called with a path that does not start with a slash? | right | right |
| H4 | Is HandleOPTIONS enabled by default? | right | right |
| H5 | What must the path passed to ServeFiles end with? | right | right |
| H6 | What happens to a panic in a handler when PanicHandler is not set? | right | **wrong** |
| H7 | What does ParamsFromContext return when the context has no params? | right | right |
| H8 | How does httprouter limit the number of requests per client? | right | right |

**fastapi-realworld-example-app**

| ID | Question | Baseline | Version 6 |
|---|---|---|---|
| F1 | What happens when a user tries to follow themselves? | partial | **wrong** |
| F2 | What is the full path of the endpoint that adds an article to the favorites? | **wrong** | **wrong** |
| F3 | How long is an access token valid? | right | right |
| F4 | Which status code does a request with a malformed or expired JWT get? | **wrong** | **wrong** |
| F5 | What does check_username_is_taken return when the user does not exist? | partial | right |
| F6 | Who is allowed to delete a comment? | **wrong** | **wrong** |
| F7 | Does updating an article check that the new title's slug is not already used by another article? | right | right |
| F8 | What does get_current_user_authorizer return when required is False? | right | right |
| F9 | How many articles are returned by default when no limit is given? | right | right |
| F10 | Can a request without an Authorization header read an article? | **wrong** | **wrong** |
| F11 | What happens when an article that is already a favorite is marked as favorite again? | partial | partial |
| F12 | How does the application send password reset emails? | right | right |
| F13 | What does ProfilesRepository.get_profile_by_username do when no requested user is given? | right | right |
| C1 | What does the login endpoint do when the password is wrong? | partial | partial |
| C2 | And when the email is unknown? | partial | right |
| C3 | What does it return on success? | right | right |

E12, J12, H8 and F12 ask about things that do not exist.

### 9.5 Descriptive development questions

**mux**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | What is returned when a variable is missing while a URL is built? | right | right | right |
| N2 | Which status does a request with a wrong method get? | **wrong** | right | right |

**cxxopts**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | What happens when a needed argument is missing on the command line? | right | right | right |
| N2 | Can parsing continue when an option is unknown? | **wrong** | right | partial |

**tenacity**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | What happens when the exponential wait becomes too large to calculate? | **wrong** | partial | right |
| N2 | How is the jitter added to the exponential waiting time? | **wrong** | right | right |
| N3 | Can two waiting strategies be added together? | right | right | right |
| N4 | Can retrying be switched off completely? | right | right | right |
| N5 | How does the library notify a Slack channel about failed attempts? | right | right | right |

**go-cache**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | Do items expire when the default duration is zero? | **wrong** | **wrong** | right |
| N2 | What happens when a number is increased for a key that is missing? | right | partial | right |
| N3 | What stops the background cleanup when the cache is no longer used? | right | right | right |
| N4 | Can the cache be saved to a file? | right | right | right |
| N5 | Which items are thrown out first when the cache reaches its maximum size? | right | right | right |

**path-to-regexp**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | What happens when a parameter has no name? | **wrong** | **wrong** | right |
| N2 | How are values encoded when a path is built? | partial | partial | right |

**ky**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | What is the longest timeout that can be set? | partial | partial | **wrong** |
| N2 | How long does a request wait before it times out by default? | **wrong** | **wrong** | **wrong** |
| N3 | What happens when hooks are given as a single function? | **wrong** | **wrong** | **wrong** |

**p-queue**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | What happens to waiting tasks when the queue is cleared? | partial | partial | right |
| N2 | How many tasks run at the same time if nothing is configured? | **wrong** | **wrong** | **wrong** |
| N3 | What happens to a task that takes longer than allowed? | partial | **wrong** | right |
| N4 | In which database are waiting tasks stored? | right | right | partial |

**python-dotenv**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | Where does the search for the file begin in an interactive session? | right | right | right |
| N2 | What is the result of loading when no variable could be set? | partial | right | right |
| N3 | Which encoding is used to read the file by default? | **wrong** | **wrong** | right |
| N4 | What happens if the directory where the search starts does not exist? | right | right | **wrong** |
| N5 | How are the secrets encrypted on disk? | right | right | right |

**cachetools**

| ID | Question | Version 6 (a) | Version 7 (a) | phi4-mini (a) |
|---|---|---|---|---|
| N1 | What happens to a result that is too big for the cache? | **wrong** | right | right |
| N2 | Which compression is used for stored values? | right | right | right |

### 9.6 Development

**mux**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| G1 | What does Router.Match return when no route matches and there is no NotFoundHandler? | right | right | right |
| G2 | What is the text of ErrMethodMismatch? | right | right | right |
| G3 | Which status code does ServeHTTP use when it redirects to the cleaned path? | partial | partial | right |
| G4 | Is StrictSlash on by default? | right | right | right |
| G5 | What does CORSMethodMiddleware do for routes without an OPTIONS matcher? | right | right | **wrong** |
| G6 | In which order does Walk visit the routes? | partial | right | partial |

**cxxopts**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| X1 | Which exception is thrown when an option is added that already exists? | right | right | right |
| X2 | What is the default vector delimiter? | right | right | right |
| X3 | What does throw_or_mimic do when exceptions are disabled? | right | right | right |
| X4 | Which class do specification and parsing derive from? | right | right | right |
| X5 | What does standard_value<bool> use as default and implicit value? | right | right | right |
| X6 | Does cxxopts read options from a YAML file? | right | right | right |

**tenacity**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| P1 | What does wait_chain raise when no strategies are given? | right | right | right |
| P2 | Does BaseRetrying stop after some number of attempts by default? | right | right | right |
| P3 | What is the default exp_base of wait_exponential? | right | right | right |
| P4 | What does wait_chain do when all strategies are used up? | right | right | right |
| P5 | How does stop_before_delay differ from stop_after_delay? | right | right | right |
| P6 | Does AttemptManager.__exit__ let an exception through? | **wrong** | **wrong** | right |
| P7 | What does RetryError.reraise raise when the last attempt failed with TryAgain? | partial | partial | partial |
| P8 | What does stop_after_delay raise when seconds_since_start is not set? | right | right | right |
| P9 | What does wait_random return? | right | right | right |
| P10 | How does tenacity store its retry statistics in PostgreSQL? | right | right | right |
| C1 | What does stop_any do? | right | right | right |
| C2 | And what does the opposite of it do? | partial | right | right |
| C3 | What does BaseRetrying.copy do? | right | right | right |
| C4 | Which attribute does its __getstate__ leave out? | right | right | right |

**go-cache**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| G1 | What does Add return when the key already exists? | partial | right | right |
| G2 | What does the NoExpiration constant equal? | right | right | right |
| G3 | Does ItemCount leave out expired items? | right | right | right |
| G4 | What does Get return when the item has expired? | **wrong** | partial | right |
| G5 | What does the janitor do? | right | right | right |
| G6 | Is the OnEvicted function called when an item is overwritten? | right | right | right |

**path-to-regexp**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| K1 | What does pathToRegexp return? | right | right | right |
| K2 | Is matching case sensitive by default? | right | right | right |
| K3 | What does compile do when a parameter is missing? | right | partial | right |
| K4 | What does match return when the path does not match? | partial | partial | right |
| K5 | How many path combinations are allowed at most? | right | right | right |
| K6 | What is the default delimiter? | right | right | right |
| K7 | What does parse throw when a quote is not closed? | right | right | right |
| K8 | How does path-to-regexp cache compiled expressions in Redis? | right | right | right |
| C1 | What kind of error does PathError extend? | right | right | right |
| C2 | What does it add to the message? | right | right | right |

**ky**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| K1 | How many times does ky retry a failed request by default? | **wrong** | right | right |
| K2 | Which HTTP status codes are retried by default? | right | partial | right |
| K3 | Is POST retried by default? | right | right | right |
| K4 | What does normalizeRetryOptions do when retry is a number? | right | right | right |
| K5 | Which header has priority when calculating the retry delay from the response? | right | right | right |
| K6 | What happens to a response that arrives after the timeout has already fired? | right | right | right |
| K7 | What does the ForceRetryError constructor throw when the options are null? | right | right | right |
| K8 | How does ky cache responses in Redis? | right | right | right |
| C1 | What does the delay function in utils/delay.ts do? | right | right | right |
| C2 | What happens if its signal is aborted? | right | right | right |
| C3 | Is the timer cleared in that case? | **wrong** | **wrong** | right |

**p-queue**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| K1 | What is the default concurrency of PQueue? | right | right | right |
| K2 | What does setPriority throw when the id does not exist? | right | right | right |
| K3 | Does the queue start automatically by default? | **wrong** | **wrong** | right |
| K4 | What does validateTimeout do with a negative timeout? | right | right | right |
| K5 | Can the strict option be used without an interval? | partial | right | right |
| K6 | What is the compaction threshold of the priority queue? | right | right | right |
| K7 | Which algorithm does lowerBound use to find the insertion index? | right | right | right |
| K8 | Which Redis client does PQueue use to share the queue between processes? | right | right | right |
| C1 | What does PriorityQueue.dequeue return when the queue is empty? | right | right | right |
| C2 | What does its enqueue do with items of equal priority? | right | right | right |

**python-dotenv**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| P1 | Does load_dotenv override variables that are already set in the environment by default? | right | right | right |
| P2 | What does dotenv_values return for a key that has no value, like a line with only foo? | right | right | right |
| P3 | What happens in set_key when quote_mode is not one of the known values? | right | right | right |
| P4 | What does unset_key return when the .env file does not exist? | right | right | right |
| P5 | Does find_dotenv raise an error when no file is found? | partial | partial | partial |
| P6 | How can loading of .env files be disabled? | right | right | right |
| P7 | Does parse_binding raise an exception when a line cannot be parsed? | right | right | right |
| P8 | Which value wins during interpolation in resolve_variables when override is true? | **wrong** | **wrong** | right |
| P9 | What does Variable.resolve return when the variable is not set and has no default? | **wrong** | **wrong** | **wrong** |
| P10 | Which class handles loading secrets from AWS? | right | right | right |
| C1 | What does set_key do? | right | right | right |
| C2 | Which function does the opposite? | partial | right | right |
| C3 | What does it return if the key does not exist? | right | right | right |
| C4 | Does it follow symlinks by default? | right | right | right |
| C5 | Which helper do both functions use to write the file? | right | partial | right |

**cachetools**

| ID | Question | Baseline | Version 7 | phi4-mini (a) |
|---|---|---|---|---|
| P1 | What does popitem of LFUCache raise when the cache is empty? | right | right | right |
| P2 | Does Cache.get raise a KeyError when the key is missing? | right | right | right |
| P3 | What happens when a value larger than maxsize is stored in a Cache? | right | right | right |
| P4 | Which timer function does TTLCache use by default? | right | right | right |
| P5 | Which item does LRUCache.popitem remove? | right | right | right |
| P6 | How does typedkey differ from hashkey? | right | right | right |
| P7 | Does methodkey include self in the key? | right | right | right |
| P8 | What is the default size of a cache element? | right | right | right |
| P9 | How does RRCache choose which item to remove? | right | right | right |
| P10 | How does cachetools store its caches in Memcached? | right | right | right |
| C1 | What does Cache.pop do when the key is missing? | partial | right | right |
| C2 | And what does setdefault do in that case? | right | right | right |
| C3 | Which class removes a random item? | **wrong** | right | right |
| C4 | What does its popitem raise when it is empty? | right | right | right |
