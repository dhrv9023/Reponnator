# How dependable are the answers? A claim-by-claim check

For engineers who work on question answering in CodeAutopsy. It records what was measured on 2026-12-25, before and after the reliability changes, and what the numbers cannot tell.

**Read this first.** The claims were judged by Claude, the AI that also wrote the changes. No human has checked them. The set is small (32 questions), and one model answers slightly differently each time. To judge the answers yourself, use `QA_RELIABILITY_REVIEW_SHEET.md`.

## Result

| | Before | After | New questions, run once |
|---|---|---|---|
| Questions | 24 | the same 24 | 8 |
| Answerable, answered right | 11 of 21 | 18 of 21 | 6 of 7 |
| Answerable, partly right | 3 | 1 | 0 |
| Answerable, wrong | 4 | 1 | 1 |
| Answerable, but refused | 3 | 1 | 0 |
| Not answerable, refused | 3 of 3 | 3 of 3 | 1 of 1 |
| Claims: correct / partly / incorrect | 56 / 6 / 15 | 83 / 5 / 5 | 24 / 2 / 6 |
| Claims that their cited lines do not show | 17 of 77 | 8 of 93 | not counted |
| Citations that exist at the commit | 87 of 87 | 97 of 97 | 35 of 35 |
| Seconds per question: median, slowest | 7.7, 49.9 | 9.5, 28.8 | 9.6, 15.7 |

The 24 questions were used while making the changes, so their "after" column is optimistic. The last column is the fairer one, and it is very small.

## Setup

- **Model:** `qwen2.5:3b` through Ollama on this machine, context window 8,192, temperature 0.1. Embeddings `all-MiniLM-L6-v2`, guard model `nli-deberta-v3-small`, guard threshold 0.55. Index, chunking and ranking were not changed.
- **Repositories:** `miguelgrinberg/microblog` at `a975ef6`, `pallets/itsdangerous` at `672971d`, `karpathy/nanoGPT` at `3adf61e`, `healthchecks/healthchecks` at `54c16e9`.
- **Questions:** written with their expected evidence before any run. Nine were asked later in a conversation, and four have no answer in the code. Some line numbers in the expected evidence were wrong and were corrected later; no expectation was changed.
- **Not used:** the protected benchmark, its labels and its held-out questions.

## The mistake that started this

"Which route calls `User.follow`?" was answered with `/main/follow/<username>`. The code says `POST /follow/<username>`. The citation was valid.

The index keeps `@bp.route` without its arguments, so the model never saw the path and guessed. The chosen functions are now read again from the stored file, with decorators and the registered route (`rag/exact_source.py`). In this check, every answer that names a route is right.

## Follow-up questions

| Follow-up | Searched as | Rank of the right code, before → after |
|---|---|---|
| Which route calls it? | Which route calls User.follow? | 4 → 2 |
| Where is the token validated? | … (API authentication) | 2 → 1 |
| How long is it valid? | How long is the token valid? (validated API authentication) | not found → 10 |
| Which exception does it raise when …? | Which exception does TimestampSigner.unsign raise when …? | 2 → 1 |
| What separator does Signer use by default? | unchanged: a new subject | not found → not found |
| Where is it called? | Where is get_lr called? | 2 → 4 |
| When does it return 409? | When does ping_by_slug return 409? | 1 → 1 |

Writing out the question takes no model call and no measurable time.

## The guard

40 statements in 14 made-up answers, plus 6 about something the code does not contain. They were written from the source before the first run, then given to the old and the new guard with the same code.

| | Before | After |
|---|---|---|
| True statements lost (of 26) | 8 | 0 |
| False statements removed (of 14) | 8 | 0 |
| False statements shown with a note that names the problem | 0 | 11 |
| False statements shown without one | 6 | 3 |
| Statements about absent things, withheld (of 6) | 4 | 6 |

This is a trade. The old guard hid more false statements and more true ones. The new guard shows both and marks what is not in the code. It was adjusted once on this set (two-digit numbers), so the set is not independent proof. The threshold stayed at 0.55: at that value the entailment model accepts 13 of the 26 true statements and 4 of the 14 false ones, so its score alone cannot decide.

In the 24 real answers it also warned without need twice: about `Conflict` (the code has only the number 409) and about "24 hours" for `86400`. "10 minutes" for `600` was the same mistake, seen in the new questions. Simple time units are accepted since then; the numbers above are from before that fix.

## Stop

Measured with the real server and the real Ollama:

| Stopped | What happened |
|---|---|
| before the model was asked | Ollama received nothing |
| between two model calls | the second call was never made |
| while the answer was written | the server ended after 0.01 s, Ollama aborted, GPU use fell from 97% to 0% |
| while the finished answer was checked | the check ran 4.6 s to its end; nothing was saved or sent |
| and a new question was asked at once | answered in 4.3 s; a similar one without a stop took 2.6 s |

Not covered: calls to Gemini and Groq are not aborted, only ignored. If the connection closes in the moment between saving and sending, the turn stays in the conversation.

## What is still wrong

- **A neighbour can be mistaken for the subject.** "What does the EmailBackend class do?" was answered with the class below it in the same file. The guard marked every sentence as supported, because each is true of *some* retrieved code. **Fixed afterwards** for a class named in the question: its own lines are now given to the model; see [ANSWER_QUALITY_EVALUATION.md](ANSWER_QUALITY_EVALUATION.md). The general weakness of the guard remains.
- **The same question can find different code.** For some questions the model writes a sample text that is used for search, and that text varies. The default grace time was right in one run and wrong in the next.
- **Search still misses code.** The default separator of `Signer` is a parameter of `__init__`, which was not found. The model invented a field for it, once with the right value and once with a wrong one; the guard withheld both.
- **Wrong wording passes** when it is close to the code: "followers" for "following", a wrong line number, `gzip` for `zlib`.
- **Notes can be noise.** "4 of 5 statements could not be confirmed" also appeared under answers that were right.

## Repeating it

The questions, outputs and scripts were kept outside the repository and are not part of it. The tests that need no model are `tests/test_exact_facts.py`, `test_followup.py`, `test_cancellation.py`, `test_qa_conversation.py` and `test_qa_integrity.py`.
