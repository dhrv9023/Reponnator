# CodeAutopsy: final project closure

Date: 2026-12-26. Commit `6facc89` plus uncommitted changes. Answer version 9. Development ends with this report.

## 1. Executive verdict

| Use | Verdict | Reason |
|---|---|---|
| Local portfolio demo | **READY WITH LIMITATIONS** | The whole journey works. About one answer in three is not fully right, so sources must be shown |
| Optional Gemini demo | **BLOCKED** | The API key was exposed and has not been replaced. The integration was tested with a fake server only |
| Private hosted deployment | **BLOCKED** | No login and no HTTPS. Possible after the steps in [DEPLOYMENT_READINESS.md](../docs/DEPLOYMENT_READINESS.md), which nobody has tried |
| Public multi-user production | **BLOCKED** | Accounts, separation of data, limits, updated dependencies and an independent security review are missing |

No failures were found within the tested scope and environments: Windows 11, Docker Desktop, Chrome, a 4 GB GPU. This is not a statement that no bugs are left.

## 2. Final architecture

A FastAPI backend downloads one commit from GitHub, parses it with Tree-sitter and builds a keyword and a vector index. A question is searched in both. The code found goes to one language model, and code builds the sources. A guard then marks or withholds what it cannot confirm. A React frontend shows the result. Details: [ARCHITECTURE.md](ARCHITECTURE.md), [AI_ENGINEERING_OVERVIEW.md](AI_ENGINEERING_OVERVIEW.md).

## 3. Provider configuration

| | Default | Optional |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | `gemini` (or `groq`, which was there before) |
| Model | `phi4-mini` | `gemini-3.5-flash-lite` |
| Key | none | `GEMINI_API_KEY` in `codeautopsy/.env` |
| Before the first question | nothing | a notice says what is sent to whom. Nothing is sent before the reader agrees |

Only the configured model is asked (`rag/provider.py`). When it fails, the app gives the reason and tries no other model. A missing `.env` means the local default. Before this work the default was Gemini, the setting `GEMINI_MODEL` had no effect, and a failure went on to a second cloud company.

## 4. Local inference validation

- 17 new questions through `/api/qa` with `phi4-mini`: results in section 10.
- Outside connections were blocked in four situations: Ollama ready, Ollama away, model not installed, answer too slow. Each gave the right result or the right reason, and nothing tried to connect to another computer. The first run of this test found usage statistics going to PostHog (D11).
- The models were already on the computer. The first start needs Hugging Face once.

## 5. Gemini integration validation

| Check | Status |
|---|---|
| Request format, separate system prompt, stop text, output limit, no tools | verified with a fake server |
| Repeats for overload, timeout and per-minute limits only, at most 4 attempts | verified with a fake server |
| Clear reasons for a missing or refused key, unknown model, used-up quota | verified with a fake server and in the browser |
| Notice first, consent for each browser tab and model, "Do not send" | verified in the browser with simulated replies, and in Docker up to the notice |
| Key never in logs, answers or errors | verified with planted values |
| **Real questions through the application** | **BLOCKED**: no replacement key |

Before this work, the benchmark sent the same 45 prompts straight to `gemini-3.5-flash-lite` with real answers ([report](evaluation/GEMINI_MODEL_BENCHMARK.md)). That shows the model's quality, not that this integration works.

## 6. Key security and rotation

- `codeautopsy/.env` still holds the key that was pasted into a chat. No question and no code was sent with it in this work. Treat it as compromised.
- The key is in no project file except `.env`, not in the Git history, not in the web bundle and not in the Docker image. Git and Docker ignore `.env`. Four test files contain invented keys on purpose.
- This work could not revoke it or create a new one. The steps are in section 20.

## 7. Defect disposition

| ID | Issue (type) | Severity | Root cause | Action | Test evidence | Final status |
|---|---|---|---|---|---|---|
| D1 | Cloud failure went on to another cloud company (defect) | critical | `rag/model_router.py` had a fixed list of models | only the configured model is asked | `test_local_only_routing.py` | FIXED AND VERIFIED |
| D2 | `GEMINI_MODEL` ignored; default was a cloud model (defect) | high | the same list; old values in `config.py` | one place decides; the default is local | `test_local_only_routing.py`; Docker without `.env` | FIXED AND VERIFIED |
| D3 | Code sent to a cloud without a notice (defect) | high | never built | HTTP 428, notice, consent; also in the command line | the same file; browser; Docker | FIXED AND VERIFIED |
| D4 | Refused keys and unknown models were repeated (defect) | medium | every error was repeated | only temporary errors are | `test_local_only_routing.py` | FIXED AND VERIFIED |
| D5 | Answers of one model served from the cache for another (defect) | medium | cache key without the model | model added to the key | `test_local_only_routing.py` | FIXED AND VERIFIED |
| D6 | Right answers with a status number withheld (defect) | high | the guard searched for "500", the code says `StatusInternalServerError` | named constants count; `rag/exact_facts.py` | `test_exact_facts.py`; 90 saved answers | FIXED AND VERIFIED |
| D7 | Follow-ups to two things, "And Run?" (defect) | medium | one subject only | `rag/followup.py` | `test_followup.py`; 3 of 3 in section 10 | FIXED AND VERIFIED |
| D8 | A bare name with several definitions (defect) | medium | one was chosen silently | a note lists them; `rag/exact_source.py` | `test_followup.py`; question S1 | FIXED AND VERIFIED (the note; the answer can still cover one only) |
| D9 | "Not in the code" stated as a fact (defect) | medium | the model sees excerpts only | note, or shown as "not enough evidence". Two more wordings were found in the Docker and demo runs | `test_exact_facts.py`, `test_qa_conversation.py` | FIXED AND VERIFIED for the known wordings |
| D10 | `60 * 24 * 7` masked as a secret (defect) | low | the rule looked at the name only | arithmetic is shown; single values stay masked | `test_evidence_extractors.py` | FIXED AND VERIFIED |
| D11 | Libraries contacted PostHog, GitHub and Hugging Face at start (defect) | high for a local tool | defaults of ChromaDB, NLTK and the model loader | statistics off; local copy first | `test_local_only_routing.py`; blocked network | FIXED AND VERIFIED |
| D12 | Right short answers without sources (defect) | medium | sources needed a name in the answer | the code named in the question is cited | `test_qa_citations.py` | FIXED AND VERIFIED |
| D13 | The command line ignored `.env` (defect) | medium | loaded by the server only | loaded for every command | `test_local_only_routing.py` | FIXED AND VERIFIED |
| D14 | `start-test.ps1` did not find `phi4-mini`, and named a personal folder (defect) | low | exact name compare; fixed path | `:latest` accepted; setting instead of a path | the changed conditions were run against the real Ollama list; the script as a whole was not started, because it opens windows | FIXED AND VERIFIED (conditions only) |
| D15 | One in three answers not fully right (model limit) | high | small model | none; sources and warnings shown | section 10 | ACCEPTED LIMITATION |
| D16 | `AbortError` in p-retry answered wrong (model limit) | medium | the model does not follow the unwrapping | none; no rule for one question | asked again today: still wrong | ACCEPTED LIMITATION |
| D17 | Facts not found by a description; wrong premises; tests read as the product (model and search limits) | medium | see [issues 4 to 6](../docs/REMAINING_CORRECTNESS_ISSUES.md) | none | earlier evaluation | ACCEPTED LIMITATION |
| D18 | Slow when the model does not fit the GPU (environment) | medium | 4.2 GB needed, 4 GB there | documented | [performance](PERFORMANCE_AND_RELIABILITY.md) | ACCEPTED LIMITATION |
| D19 | Evaluation written and graded by an AI (evaluation limit) | medium | no human reviewer | stated wherever numbers appear | - | ACCEPTED LIMITATION |
| D20 | No login, root in the container, old Python packages (deployment blocker) | high on a server | built for one local user | documented; ports on loopback only | `test_request_origin.py` | ACCEPTED LIMITATION locally; blocks hosting |
| D21 | Home page says "Groq-powered AI" (text) | low | old text | the home page must stay unchanged | - | ACCEPTED LIMITATION |
| D22 | `google-generativeai` is still in `requirements.txt` but unused (trade-off) | low | replaced by plain HTTP | removing it forces a download of several GB | - | ACCEPTED LIMITATION |
| D23 | Exposed API key (security) | critical | pasted into a chat | not used | section 6 | REQUIRES USER ACTION |
| D24 | Real Gemini answers through the app (environment) | high for the Gemini demo | D23 | mock tests done | section 5 | BLOCKED BY MISSING ACCESS OR CONFIGURATION |

D5, D11, D12 and D14 were found during this work. To reproduce D15 to D17, ask the questions named in [REMAINING_CORRECTNESS_ISSUES.md](../docs/REMAINING_CORRECTNESS_ISSUES.md).

## 8. Guard corrections

The guard was not switched off and no threshold was changed. Replayed on the 90 saved benchmark answers, it withholds 1 `phi4-mini` answer instead of 3. The two released answers are right; the one still withheld says 204, which is wrong. For Gemini it withholds none, as before. The guard compares text and scores sentences. It does not prove that an answer is right.

## 9. Follow-up corrections

"And Run?" repeats the last question with the new name. "The two", "both" and "they" mean the last two names. The rules are for English.

Not solved: in Docker, "Which class does that exception inherit from?" got "`BadSignature` inherits from `BadSignature`". The right class is `BadData`. A name that only the last answer mentioned is a weak hint by design, because answers can be wrong.

## 10. Answer-quality results

These numbers are separate and must not be added up.

| Set | Model | Right | Partly | Wrong |
|---|---|---|---|---|
| Held out 4: 45 questions, three unseen repositories, graded blind | `phi4-mini` | **30** | 4 | 11 |
| The same prompts, graded blind | `gemini-3.5-flash-lite` | **40** | 3 | 2 |
| In the app: 17 new questions, invented small project, **not blind** | `phi4-mini` | **13** | 3 | 1 |
| In the app | `gemini-3.5-flash-lite` | not run (D24) | | |

With the corrected guard, the first line would be 32 right. That is a calculation on saved answers, not a new measurement, so 30 stays the headline.

In the app set: follow-ups 3 of 3, unanswerable question 1 of 1, claim of absence 1 of 1, nothing withheld. The wrong answer missed a default (the gold tier makes a parcel express). The expected answers were written before the first run and not changed. After it, small fixes were made and the set was run again; the grades stayed the same. Files: `codeautopsy/eval/in_app/`.

**AbortError in p-retry:** `onAttemptFailure` in `index.js` throws `unwrapAbortError(...)`, so the caller gets the error inside. On the same saved prompt Gemini was right and `phi4-mini` wrong. Asked in the final app, `phi4-mini` was wrong again.

## 11. Citation validation

Sources are built from the index, so file and lines exist at the analysed commit (`tests/test_qa_citations.py`). The browser check opens a source and compares the marked lines. In the app set, 15 of 16 answers with deciding code listed its file. A source shows where to look; it does not prove the sentence.

## 12. Evaluation limitations

- The sets are small. A difference of a few answers means little.
- An AI assistant wrote the questions, the expected answers and the grades. No person reviewed them independently.
- The app set was graded by its author with the model known, on a small invented project. It is easier than a real repository.
- Wording can change between runs.

## 13. Frontend validation

| Check | Result |
|---|---|
| Lint, type check, build | no problems |
| Unit tests | 10 passed |
| Layout, history and network check, two themes at desktop and phone width | 51 passed |
| Whole journey with a real backend and `phi4-mini`, on a production build | 78 passed |

The journey covers: submit a repository, stages, overview, question, source panel, follow-up, reload, switch of repository, an unanswerable question, each failure reason, the cloud notice, an unreachable backend and phone width. Replies of the cloud model were simulated.

## 14. Backend validation

Full suite on the final code: **1,501 passed, 0 failed, 0 skipped** in 52 files. The files ran in five parallel processes, each with a temporary data folder and with a stand-in for every language model. Two tests read from GitHub.

## 15. Docker validation

New images were built next to the existing ones; none was deleted.

| Image | Size |
|---|---|
| `codeautopsy-final-backend:latest` | 3.24 GB |
| `codeautopsy-final-frontend:latest` | 103 MB |
| `codeautopsy-qa-backend`, `codeautopsy-qa-frontend` (earlier) | 3.24 GB, 103 MB |

Tested with a new volume and no `.env`: start, Ollama on the host, analysis of `itsdangerous`, question, unknown repository (409), Ollama away and back, cloud setting without consent (428), data kept across four containers. One of the four answers was right, one was wrong (section 9), one was imprecise ("returns the signature"; it returns the value with the signature), and the unanswerable question was declined.

The containers were started one by one, because `docker compose` would have used the real data folder. The compose file itself was only checked for validity. The run was repeated on the final images. Linux hosts were not tested.

## 16. Performance

`phi4-mini` on a 4 GB GPU: 2.5 s of model time at the median for the small project. On real repositories a whole answer took 6.9 s at the median, and one in twenty about 20 s. The first question after a start is slower. More: [PERFORMANCE_AND_RELIABILITY.md](PERFORMANCE_AND_RELIABILITY.md).

## 17. README and documentation

**README, changes:** local by default instead of "local if you want"; the setup no longer asks to change `.env`, because the defaults are right; no cloud key needed; a new section on local and cloud models with the privacy warning; test count; link to the document index. The version before is `docs/history/README_BEFORE_CLOSURE.md`; `docs/README_PREVIOUS.md` was not touched.

**Structure:** `docs/` now holds the current documents and an [index](../docs/README.md). Records moved to `docs/evaluation/` and `docs/history/`. A review record from the project root moved to `codeautopsy/eval/review/`. All were moved, none deleted.

**Corrected where outdated:** `.env.example`, development guide, security, deployment, testing, technology, overview documents, the text of the help chat and four pages of the Academy. Other Academy pages describe the state on their own date.

## 18. Resume and demo readiness

The [demo script](../docs/DEMO_SCRIPT.md) uses questions that were asked again today with `phi4-mini`; all three answers were right. The [résumé entry](RESUME_PROJECT_ENTRY.md) uses the numbers of section 10. Neither claims production use. There are no screenshots or recordings in the repository.

## 19. Accepted limitations

D15 to D22. In short: answers can be wrong without a warning, search can miss code, nothing is executed, English follow-ups only, one user, no login.

## 20. What the owner has to do

1. **Replace the key.** In [Google AI Studio](https://aistudio.google.com/app/apikey) delete the old key and create a new one. Put it after `GEMINI_API_KEY=` in `codeautopsy/.env`. Never paste it into a chat.
2. **Only for a Gemini demo:** in `codeautopsy/`, run `venv\Scripts\python.exe -m eval.in_app.run gemini --i-agree-to-send`. It sends the invented project to Google. Compare the answers with `eval/in_app/questions.json`. Then set `LLM_PROVIDER=gemini` and restart the backend.
3. **Review and commit** the changes. The moved documents appear in Git as deleted and new.
4. **Choose a licence** before publishing.

## 21. Files changed in this work

- **Models and privacy:** `rag/provider.py` (new), `llm_client.py`, `model_router.py`, `cache_layer.py`, `rag_pipeline.py`, `query_processor.py`, `hybrid_retriever.py`; `config.py`, `main.py`; `api/routers/qa.py`, `story.py`; `api/middleware/`; `api/models/`; `api/services/model_status.py`; `chunking/embedder.py`, `vector_store.py`; `utils/local_models.py` (new)
- **Answers:** `rag/exact_facts.py`, `exact_source.py`, `faithfulness_guard.py`, `followup.py`, `response_formatter.py`; `parsing/extractors/redaction.py`
- **Frontend:** `src/api/client.ts`, `components/product/AskPage.tsx`, `components/Story/useStoryData.ts`, four files in `src/academy/content/`, `scripts/journey-check.mjs`
- **Tests:** `test_answer_correctness.py`, `test_cancellation.py`, `test_evidence_extractors.py`, `test_exact_facts.py`, `test_followup.py`, `test_index_consistency.py`, `test_local_only_routing.py`, `test_phase4.py`, `test_qa_citations.py`, `test_qa_conversation.py`
- **Evaluation:** `eval/in_app/` (new)
- **Other:** `README.md`, `.env.example`, `api/help_knowledge.md`, `start-test.ps1`, and the documents of section 17

`start-test.ps1` without options used a temporary test folder on this computer. It now uses the folder in `CODEAUTOPSY_TEST_DATA`, or else the real data folder.

## 22. Git and protected data

Compared by checksum with the state before this work: the home page, question sets, labels, benchmark outputs, review records and `docs/README_PREVIOUS.md` are unchanged. The real data folder is unchanged and empty. No file from before is missing. The earlier QA and release reports were moved without changing a byte. In `GEMINI_MODEL_BENCHMARK.md`, `ENGINEERING_DECISION_SUMMARY.md` and `ENGINEERING_ROADMAP.md` only paths of links changed.

Nothing was staged, committed or pushed. `HEAD` is still `6facc89`.

## 23. Release gate

| Area | Item | Answer |
|---|---|---|
| Security | No key in code, bundle, history, image or logs | yes |
| | Exposed key replaced | **no** |
| | Notice before the first cloud request | yes |
| Models | Local default works without settings | yes |
| | No silent change of model | yes |
| | Gemini tested through the app with real answers | **no** |
| Reliability | Full backend and frontend checks pass | yes |
| | Failures are explained and can be recovered from | yes, in the tested cases |
| Product | Whole journey, desktop and phone, dark and light | yes |
| | Docker | yes, with the limits of section 15 |
| Portfolio | README, demo and résumé match the measurements | yes |
| Git | Nothing staged, protected data unchanged | yes |

**Final readiness:** ready to show locally with the limits above. Not ready for Gemini, a server or the public until the points in sections 1 and 20 are done.
