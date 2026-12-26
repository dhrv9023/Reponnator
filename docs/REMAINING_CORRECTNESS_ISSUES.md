# Remaining correctness issues

Date: 2026-12-26, answer version 9. Numbers and all graded questions: [ANSWER_QUALITY_RESULTS.md](../project-records/evaluation/ANSWER_QUALITY_RESULTS.md). "Blocks a demo" means a local demonstration with sources open, not a public service.

To reproduce an example, analyse the repository, ask the question in a new conversation and compare it with the file named. Wording can change slightly between runs.

Development has ended. The open issues are accepted limitations of the finished project; "Next" says what would help, not what is planned.

| # | Weakness | Severity | Blocks a demo? |
|---|---|---|---|
| 1 | One in three answers about a new repository is not fully right | high | no, if it is said openly |
| 2 | The guard takes status numbers for inventions | **fixed** | no |
| 3 | Follow-ups that point to two things | **fixed** for the usual forms | no |
| 4 | Some facts are not found by a description | medium | no |
| 5 | A wrong premise about files is sometimes accepted | medium | no |
| 6 | Tests are read as if they were the product | medium | no |
| 7 | Sources do not prove sentences | medium | no |
| 8 | Hidden numbers through secret masking | **fixed** | no |
| 9 | Slow answers when the model does not fit the GPU | medium | no, ask once before |

## 1. One in three answers is not fully right

- **Example:** `gorilla/handlers`: "Can a GET request be turned into a DELETE by a header?" `phi4-mini` says yes. `HTTPMethodOverrideHandler` in `handlers.go` handles POST only.
- **An exception that carries another one:** `sindresorhus/p-retry`: "What happens when the retried function throws an AbortError?" `phi4-mini` says the promise rejects with the AbortError. `onAttemptFailure` in `index.js` rejects with the error *inside* it. That function was among the listed sources. On a similar question with the same code for both models, Gemini 3.5 Flash-Lite was right and `phi4-mini` wrong.
- **Impact:** the reader cannot tell from the text which answer is wrong. Several wrong ones carry no warning.
- **Next:** use `phi4-mini`. On a computer with 8 GB of GPU memory, measure a 7B model with new sealed questions. More prompt rules are not worth trying: they gained nothing on new repositories.

## 2. Fixed: the guard took status numbers for inventions

`gorilla/handlers`: "What does the client get when a handler panics?" The model wrote "500", the code says `http.StatusInternalServerError`, and the guard withheld the right answer. A status number now counts as known when its named constant is in the code (`rag/exact_facts.py`, `tests/test_exact_facts.py`). Replaying the 90 saved benchmark answers released two right answers and no wrong one. A number that is not in the code is still refused.

## 3. Fixed for the usual forms: follow-ups that point to two things

"And Run?" repeats the previous question with the new name. "The two", "both" and "they" mean the last two names asked about (`rag/followup.py`, `tests/test_followup.py`). The rules are for English, and other wordings can still fail.

## 4. Some facts are not found by a description

- **Example:** `pallets-eco/cachelib`: "Which permissions do cache files get on Linux?" `0o600` is in `file.py`, but it does not reach the prompt.
- **Impact:** the tool says that something is not in the code although it is. On held out 4 this concerned 2 of 42 questions, on held out 2 it was 6.
- **Next:** nothing now. Naming the class or file helps the user today. Any change to search needs a new sealed set, because the last one helped one repository and cost on another.

## 5. A wrong premise about files is sometimes accepted

- **Example:** `sindresorhus/p-retry`: "In which file are failed attempts logged?" All versions name a test file. The library logs nothing.
- **Impact:** a confident false statement. 1 of 3 such questions on held out 4, none on the other sets.
- **Next:** collect more questions of this kind first. One example is not enough to design a fix.

## 6. Tests are read as if they were the product

- **Example:** `robfig/cron`: "Are crashes in a job caught by default?" The answer is "Yes" and describes `TestChainRecover`. `New` in `cron.go` uses an empty chain, so the right answer is no.
- **Impact:** behaviour of a test setup is reported as the default.
- **Next:** mark test code in the prompt, then measure.

## 7. Sources do not prove sentences

- **Example:** `gorilla/sessions`: "Is the secure flag set by default for sessions stored in cookies?" `phi4-mini` says yes, which is right, but explains it with `NewCookie`. The reason is `Secure: true` in `NewCookieStore`.
- **Impact:** a source shows where to look. It does not confirm the sentence. On held out 4 the first source held the deciding code in 20 to 22 of 42 answers.
- **Next:** keep the wording "sources to check" in the interface. A proof per sentence was not measured and is not planned.

## 8. Fixed: hidden numbers through secret masking

`ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7` is shown now. Arithmetic with small numbers is not a secret; a single plain number under a secret name stays hidden (`parsing/extractors/redaction.py`, `tests/test_evidence_extractors.py`).

## 9. Slow answers when the model does not fit the GPU

- **Example:** `phi4-mini` with 8,192 tokens of context needs 4.2 GB. On the 4 GB test GPU half of it runs on the processor: median 6.9 s, but one in twenty answers takes about 20 s.
- **Impact:** waiting during a demo. The first answer after a start is the slowest.
- **Next:** ask one question before a demo. `qwen2.5:3b` stays available as the faster and weaker choice.

## Also accepted

- **"This is not in the code"** covers only the code that the search found. The app now says so below such an answer.
- **One name, several functions:** a note lists all definitions when a question uses a bare name. The answer itself may still describe only one of them.
- **Missing details:** in the last test with 17 new questions about an invented project, 13 answers were right, 3 left something out and 1 was wrong (a condition that applies by default).
