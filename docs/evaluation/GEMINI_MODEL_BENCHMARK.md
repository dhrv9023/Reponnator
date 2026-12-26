# Gemini model benchmark

Date: 2026-12-26. Isolated comparison on the 45 questions of held out 4. The application, its settings, the guard, the labels and the README were not changed. Files: [codeautopsy/eval/gemini_benchmark/](../../codeautopsy/eval/gemini_benchmark/).

## 1. Recommendation

**Keep `phi4-mini` as the local model. Offer Gemini 3.5 Flash-Lite as an optional cloud setting, after the two checks in section 7. Nothing can be said about Gemini Helium.**

- Gemini 3.5 Flash-Lite gave 40 fully right answers of 45, `phi4-mini` 30. The rule set before the run asked for at least 5 more and no more invented answers. It is met.
- Part of the gap comes from the guard, not the model. Without it the gap is 40 to 32, which 45 questions do not prove.
- The price is that questions and code leave the computer.

## 2. Why not Gemini Helium

`gemini-helium` was requested and started first. The key is on the free tier, which allowed 20 Helium requests a day and 5 a minute. The service was also overloaded: single answers took 11 to 182 s. It returned 11 of 45 answers before the daily limit. They are saved and were **not graded**, because a part of the questions gives no fair result.

The owner had asked for a Gemini model that can finish. `gemini-3.5-flash-lite` was chosen for its speed and limits before any of its answers was seen, and it answered all 45 from the start. It is a smaller model than Helium, so its result must not be read as Helium's.

## 3. Setup

| | |
|---|---|
| Questions, system prompt, code and its order | byte for byte the 45 prompts saved from the `phi4-mini` run |
| Temperature, stop text | 0 and `</answer>` for both |
| Output limit | 600 tokens; Gemini additionally gets the 8,192 the application already grants it for thinking. It used none |
| Tools, web search, grounding | none sent; no response contained grounding data |
| After the model | the unchanged pipeline of answer version 8: guard, warnings, sources |
| Control | the saved `phi4-mini` texts, sent through the same replay, gave the 45 known final answers exactly |
| Grading | the criteria of [ANSWER_QUALITY_RESULTS.md](ANSWER_QUALITY_RESULTS.md), section 8. Both answers in random order, without names, fixed before the key was opened |

One deviation: in python-slugify C3 the pipeline built a slightly different follow-up prompt during the replay. Gemini had answered the original one; only the choice of sources can be affected.

## 4. Results

| | Gemini 3.5 Flash-Lite | `phi4-mini` |
|---|---|---|
| **Fully right** | **40 of 45** | **30 of 45** |
| Partly right | 3 | 4 |
| Wrong | 2 | 11 |
| gorilla/handlers, right / partial / wrong | 13 / 1 / 1 | 8 / 1 / 6 |
| p-retry | 14 / 1 / 0 | 9 / 1 / 5 |
| python-slugify | 13 / 1 / 1 | 13 / 2 / 0 |
| Final answers with a false or unsupported statement | 3 of 45 | 9 of 45 |
| Unanswerable questions answered correctly | 3 of 3 | 2 of 3 |
| Answerable, but refused or "not in the code" | 2 of 42 | 4 of 42 |
| Follow-up turns right | 6 of 6 | 4 of 6 |
| Sources contain the deciding code | 38 of 42 | 32 of 42 |
| The first source does | 29 of 42 | 22 of 42 |
| Right answers that carry a warning | 16 of 40 | 14 of 30 |

**Is the difference real?** Only Gemini was right on 13 questions, only `phi4-mini` on 3 (exact paired test, p = 0.02). The guard replaced two right `phi4-mini` answers (handlers L3 and L7) because of status numbers, a known fault. Counting the text before the guard, it is 12 to 4 (p = 0.08). The direction is clear, the size is not.

**Quotes:** Gemini quoted 228 pieces of code. 224 are in the prompt word for word. Of the other 4, three are shortened names and one is a rewritten condition. It gave line numbers in 3 answers, and one of them (p-retry T3) is a few lines off. `phi4-mini` quoted 36 pieces, all exact.

### Time, tokens and cost

| | Gemini 3.5 Flash-Lite | `phi4-mini` |
|---|---|---|
| Model time, median / p95 | 1.2 / 1.7 s | 4.7 / 9.7 s |
| The same with repeated requests | 1.2 / 8.2 s | - |
| Failed requests | 5 (all "high demand"), each worked when repeated | 0 |
| Tokens in / out | 107,418 / 3,405 | not recorded |
| Cost at the paid price of $0.30 and $2.50 per million | $0.04 for 45 questions, about $0.91 for 1,000 | none |

This run was free. The time covers the model only; search and guard come on top (median 6.9 s in total for `phi4-mini`). The total time with Gemini was not measured.

## 5. Where the two disagree

| Question | Gemini | `phi4-mini` | What happened |
|---|---|---|---|
| handlers L3 | partial | wrong | Gemini leaves out the Allow header. The guard removed a right `phi4-mini` answer |
| handlers L7 | right | wrong | the guard removed a right `phi4-mini` answer |
| handlers L9 | right | wrong | `phi4-mini` says a GET can become a DELETE; only POST can |
| handlers L10 | right | wrong | `phi4-mini` overlooks the default `*` |
| **handlers L12** | **wrong** | right | Gemini says "This is not in the code" although it is |
| handlers C1 | right | partial | `phi4-mini` names the field, not the effect |
| handlers C2 | right | wrong | `phi4-mini` wrote 204 instead of 200; refused by the guard |
| handlers C3 | right | wrong | `phi4-mini` names the wrong function |
| p-retry T3 | right | wrong | `phi4-mini` explains AbortError instead |
| p-retry T6 | partial | wrong | Gemini names the limit without its value; `phi4-mini` says it can be infinite |
| p-retry T7 | right | wrong | `phi4-mini` invents 80 ms |
| p-retry T8 | right | partial | `phi4-mini` leaves out the rejection |
| p-retry T11 | right | wrong | `phi4-mini` names a log file that does not exist |
| p-retry T12 | right | wrong | `phi4-mini` misses that the error is unwrapped |
| **python-slugify U3** | **wrong** | right | Gemini says "This is not in the code" although it is |
| python-slugify U8 | right | partial | `phi4-mini` does not say before or after what |
| **python-slugify U9** | **partial** | right | Gemini describes the pattern, not that commas are removed |
| python-slugify U10 | right | partial | `phi4-mini` leaves out the exit code |

Gemini's two wrong answers are both a denial of something that is in the prompt.

## 6. What limits this result

- 45 questions from three public libraries, one run per model.
- One grader (Claude), who also wrote the questions. Names were hidden, but Gemini's longer, bulleted style is easy to recognise, so the grading was not truly blind.
- A second blind grading of `phi4-mini` gave the same totals, but two single grades changed places (p-retry T4, python-slugify U8). The published grades are used here.
- Both models may know these libraries from training. A cloud model probably knows them better, and private code would not have that advantage.
- The application's own Gemini client was not tested. It joins the two prompt parts, sets no stop text, and uses `gemini-2.5-flash` unless told otherwise.

## 7. Before offering the cloud setting

1. Repeat the comparison on a new sealed set, best with code the models cannot know, through the application's own Gemini client.
2. State in the setup guide that questions and code go to Google, and that Google's price page says free-tier content is used to improve its products. Private code should stay with the local model or a paid plan.

To judge Helium, the 45 questions need three days on the free tier or a paid key. At its list price of $1.50 and $7.50 per million tokens that is well under $1. Fixing the guard's status numbers first would help every model.

## 8. The key

It was read from the environment variable `GEMINI_API_KEY`, sent only in a request header, and never written into the project or an output file. A search of both found no copy. `codeautopsy/.env` is ignored by Git, and the frontend does not use the variable.

## 9. Every question

**gorilla/handlers**

| ID | Question | Gemini 3.5 Flash-Lite | phi4-mini |
|---|---|---|---|
| L1 | Which status does ContentTypeHandler return for an unsupported content type? | right | right |
| L2 | Which request methods does ContentTypeHandler check? | right | right |
| L3 | What does MethodHandler answer to an OPTIONS request that has no own handler? | partial | **wrong** |
| L4 | What does CanonicalHost do when the domain cannot be parsed? | right | right |
| L5 | What is the largest value MaxAge accepts? | right | right |
| L6 | Which compression is chosen when the level is invalid? | right | right |
| L7 | What does the client get when a handler panics? | right | **wrong** |
| L8 | Which header is used first to find the address of the client? | right | right |
| L9 | Can a GET request be turned into a DELETE by a header? | right | **wrong** |
| L10 | Which origins are allowed when nothing is configured? | right | **wrong** |
| L11 | How does the package limit the number of requests per minute? | right | right |
| L12 | Is the stack trace printed after a crash by default? | **wrong** | right |
| C1 | What does IgnoreOptions do? | right | partial |
| C2 | Which status do OPTIONS requests get without it? | right | **wrong** |
| C3 | How can that status be changed? | right | **wrong** |

**sindresorhus/p-retry**

| ID | Question | Gemini 3.5 Flash-Lite | phi4-mini |
|---|---|---|---|
| T1 | How many retries does pRetry make by default? | right | right |
| T2 | What does pRetry throw when the forever option is given? | right | right |
| T3 | What happens when the function throws something that is not an error? | right | **wrong** |
| T4 | Is a TypeError retried? | right | right |
| T5 | What does calculateDelay return when minTimeout is 0? | right | right |
| T6 | What is the longest possible delay between two attempts? | partial | **wrong** |
| T7 | How much longer does each wait get by default? | right | **wrong** |
| T8 | What happens to a running wait when the signal is aborted? | right | partial |
| T9 | Can a negative number of retries be given? | right | right |
| T10 | What does a factor of 0 do? | right | right |
| T11 | In which file are failed attempts logged? | right | **wrong** |
| T12 | Which error does the caller get after an AbortError was thrown inside the function? | right | **wrong** |
| C1 | What does makeRetriable return? | right | right |
| C2 | Which arguments does the returned function pass on? | right | right |
| C3 | What is the first waiting time by default? | right | right |

**un33k/python-slugify**

| ID | Question | Gemini 3.5 Flash-Lite | phi4-mini |
|---|---|---|---|
| U1 | Which algorithm does slugify use by default? | right | right |
| U2 | What does slugify raise for an unknown algorithm? | right | right |
| U3 | Is the result shortened by default? | **wrong** | right |
| U4 | What does the modern algorithm do when max_length is True? | right | right |
| U5 | How are bytes turned into text? | right | right |
| U6 | Which library converts foreign letters when backend is auto and Unidecode is not installed? | right | right |
| U7 | Does the command line tool accept a text argument together with --stdin? | right | right |
| U8 | What does replacement_stage control? | right | partial |
| U9 | What happens to commas between digits? | partial | right |
| U10 | What does the command line tool do when the user presses Ctrl+C? | right | partial |
| U11 | How are generated slugs stored in a database? | right | right |
| U12 | What does add_uppercase_char do? | right | right |
| C1 | What is the default separator of slugify? | right | right |
| C2 | Are the letters made lower case by default? | right | right |
| C3 | And are Unicode characters kept? | right | right |
