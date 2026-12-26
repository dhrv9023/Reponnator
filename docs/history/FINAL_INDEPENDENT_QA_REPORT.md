# CodeAutopsy: final independent QA report

Date: 2026-12-25. Branch `main`, commit `6facc89`, tested with all uncommitted work in place.

Results come from commands run during this audit. Earlier project reports were treated as claims, not as proof. Anything not run is listed as not run.

## 1. Executive verdict

> Sections 1 to 25 describe the first audit and are unchanged. Most open defects were fixed afterwards. Section 26 has the new measurements and the current score, 7.4 / 10.

**B: good portfolio release with limitations. Local Portfolio Score: 7.1 / 10.**

- The core journey works: submit a repository, read the overview, ask questions, open the cited source.
- No P0 or P1 defect is open. No failures were found in the final browser journeys, within the tested scope and environment (section 2).
- The audit found nine small defects that could be fixed safely. All nine are fixed, with 16 regression tests. The most serious let deleted code stay searchable after a repository was fetched again.
- The main limitation is answer quality. With `qwen2.5:3b`, 18 of 22 answerable questions had the right main point, and 7 of those 18 also contained a wrong detail. Two answers were wrong and two were incomplete or contradictory.
- It is not ready for hosting. There is no login, and Docker could not be tested.

| Use | Verdict |
|---|---|
| Local, one user | Ready, with the limits above disclosed |
| Private hosted demo | Not ready |
| Public service | Not ready |

## 2. Scope and environment

| Item | Value |
|---|---|
| System | Windows 11 Home, 15.2 GB RAM (1.3 to 3.2 GB free during the tests), RTX 2050 4 GB |
| Runtime | Python 3.12.10, Node 26.15.1, Chrome (headless) |
| Model | Ollama 0.40.25, `qwen2.5:3b` Q4_K_M, 8192-token context, fully on the GPU |
| Embeddings and guard | `all-MiniLM-L6-v2`, `nli-deberta-v3-small`; reranker off (project default) |
| Test data | Disposable data folders, synthetic repositories, and `pallets/itsdangerous` at `672971d` |

Not covered: macOS, Linux, Docker, Firefox, Safari, real screen readers, cloud model providers.

## 3. System inventory

- **Backend:** FastAPI, tree-sitter parsing, chunking, MiniLM embeddings in ChromaDB, BM25, rank fusion, a faithfulness guard, SQLite job store, in-process background jobs.
- **Frontend:** React 18, TypeScript and Vite. Views: home, repositories, analysis, overview, ask, architecture, report, academy.
- **API:** 27 routes under `/api`. Only `DELETE /api/repos/{key}` needs a token.
- **Tests:** 47 backend test files at the start, plus two browser scripts. There are no frontend unit tests.

## 4. Test matrix

| Area | Status | Result |
|---|---|---|
| Backend suite, before fixes | Pass | 1,311 of 1,311 |
| Backend suite, final, on the project itself | See section 5 | 1,325 of 1,327 in the full run; the other 2 hit GitHub's hourly limit (D17) and passed when rerun |
| Type check, production build | Pass | No errors |
| ESLint | Known problems | 8 errors and 3 warnings, the same 11 as documented |
| Browser journey, live model | Pass | 73 of 73 (one optional check needs a second repository) |
| Report pages, fixture backend | Pass | 51 of 51 |
| Layout: 6 views, 6 sizes, 2 themes | Pass | No horizontal overflow in 72 combinations |
| API contract and hostile input | Pass after fixes | Section 13 |
| Language fixtures, 9 languages | Partial | Gaps in TypeScript, Java and C++ |
| Answer evaluation, 25 questions | Measured | Section 10 |
| npm advisories | Measured | 0 in production, 19 in development tools |
| Python advisories | Not run | `pip-audit` is not installed |
| Docker | Blocked | Daemon not running |
| Clean install | Not run | Needs large downloads |

## 5. Commands and results

| Command | Result |
|---|---|
| `python -m pytest codeautopsy/tests` in parallel parts, original code | 230 + 463 + 618 = 1,311 passed |
| Same, final code in the project folder | 18 + 230 + 591 + 486 = 1,325 passed, 2 failed |
| `npx tsc -b`, `npx vite build` | Exit 0 |
| `npx eslint .` | 11 problems |
| `node scripts/journey-check.mjs` | 73 passed, 0 failed |
| `node scripts/browser-check.mjs` | 51 passed, 0 failed |
| `npm audit --omit=dev` / `npm audit` | 0 / 19 (2 critical, 6 high, 11 moderate) |
| `pip check` | No broken requirements |

Two tests in `test_phase1.py` (`TestIntegration`) call the real GitHub API. They fail whenever the anonymous limit of 60 requests an hour is used up, which happened during this audit. Both passed on the original code at the start, and both passed on the final code when rerun after the limit reset.

## 6. Repository and language coverage

Expectations were written by hand before the fixtures were parsed.

| Language | Result |
|---|---|
| Python, Go, Rust, C, TSX | Every expected function and class found |
| JavaScript | Expected items found. `function*` generators, class expressions and functions assigned to properties are missed |
| TypeScript | `abstract class` is not recorded as a class; its methods lose their parent |
| Java | `record` is not recorded; methods of an `enum` lose their parent |
| C++ | **Methods defined inside a class body are not indexed as functions.** One was recorded under its parameter's name (`v` instead of `push`) |

The C++ gap affects most header-only code.

## 7. Ingestion and parsing edge cases

- **Addresses:** 33 forms tried. Look-alike hosts, other hosts, traversal, control characters and `file:` or `javascript:` addresses are refused. SSH, `.git`, `www` and mixed-case forms work.
- **Wrong version served (D10, open):** once a repository is analysed, a link to another branch or commit returns the first analysis and reports success. `/tree/feature/x` is read as branch `feature`.
- **File filter:** dependencies, builds, minified files, binaries, keys and `.env` are skipped. Files over 500 KB are skipped with a reason.
- **Damaged files:** syntax errors, CRLF, tabs, a byte-order mark, form feeds, U+2028, truncated code and 3,000 nested brackets caused no crash. Line numbers stayed correct.
- **Identical files:** only one of several identical files was indexed (D3, fixed).
- **No supported source:** the job failed with a local file path in the message (D6, fixed).
- **Case-only name differences on Windows (D13, open):** `a/u.py` shows the content of `A/U.py`.

## 8. Retrieval, cache and isolation

- **Stale code (D1, fixed):** after a new fetch, indexing without `force` left the old vectors in place. The reproduction kept 6 of 10 vectors from the old version, including a deleted file. The interface reaches this state when a refresh is interrupted and then finished later. After the fix, a live replay gave 214 vectors for 214 chunks and none left over.
- **Partial index (D2, fixed):** an incremental run rewrote the keyword index with only the changed files.
- **Isolation:** conversations and answers stayed with their repository in the tests that covered this. Citations came only from the repository asked about.
- **Not re-measured:** the project's retrieval benchmark was not repeated, so its published recall figures are neither confirmed nor disputed here.

## 9. Model and conversation results

- **Latency:** median 12.9 s and maximum 38.9 s over 25 questions. Other tests shared the machine for part of this, so an idle machine should be somewhat faster.
- **Conversation:** in ten turns, seven had the right main point, two were wrong, and one covered only half the question.
- **Follow-ups are the weak spot.** "Is that exception caught anywhere in the same class?" was answered about a different class. "How does TimestampSigner change the first method?" was answered about the wrong method, with an invented history.
- **Model unavailable:** with Ollama down, the model missing, or no Gemini key, the app returns the code it found and says why there is no answer.
- **Health check (D12, open):** `/api/health` reports `ok` in all three of those cases.

## 10. Answer evaluation

**Method.** 25 questions on one Python repository: 12 single questions, 3 questions about things that do not exist, and one ten-turn conversation. Expected answers were written from the source and hashed before the model was asked. One reviewer graded the results (self-reviewed). The sample is small and covers one repository, so treat it as an indication, not a benchmark.

| Group | Right main point | Incomplete or contradictory | Wrong |
|---|---|---|---|
| Single questions (12) | 11 | 1 | 0 |
| Conversation (10) | 7 | 1 | 2 |
| **Answerable (22)** | **18 (82%)** | **2** | **2** |
| Nonexistent things (3) | 3 correctly refused | | |

Seven of the 18 right answers also contained a wrong detail. Examples:

- An error was said to be caught in `verify_signature`; it is not.
- Signing was said to protect confidentiality; it does not.
- Code from the verify method was presented as the signing method.

One answer quoted the rule on separators correctly and then stated the opposite.

**The guard.** It flagged all three answers that contained invented code. Six other answers carried the note "could not be confirmed": three had real errors, including one of the two wrong conversation answers, and three were correct. The other wrong conversation answer, which invented a behaviour, had no warning. Confidence was `medium` for 21 of the 22 answers, including both wrong ones, so it does not help a reader tell them apart.

## 11. Citations: existence and support

- **Existence:** 102 of 102 citations point to a real file and valid lines.
- **Quoted code:** 9 of 133 quoted lines were not in the repository. All were in the three answers the guard flagged.
- **Support:** in 17 of the 18 right answers, at least one cited range contains the code that proves the main point. Support was judged per answer, not for every citation.
- **Extra sources:** many answers also cite places that are related but prove nothing. In 8 answers the source list in the text repeats a line.

## 12. Frontend, browser and accessibility

- The journey covers submission, stages, overview, source panel, questions, follow-ups, stopping an answer, reload, error states and a phone-sized screen. There were no uncaught page errors.
- Visible controls have names, element ids are unique, and focus returns correctly when the source panel closes.
- **Open, minor:** the home page has no `h1`. The architecture page logs invalid HTML nesting (`<p>` inside `<p>`).
- **Privacy:** pages load fonts from Google and `db.onlinewebfonts.com`, so those hosts see each visit. Without internet access the fonts fall back.
- Colour contrast and screen readers were not tested.

## 13. API, database and concurrency

- Path traversal, Windows device names, drive letters and alternate streams return 404. Oversized, malformed and wrongly typed bodies return 422.
- Foreign origins and host names return 403.
- Twelve simultaneous parse requests started one job; the other eleven got 409. Eighty parallel reads took 0.7 s with no errors.
- **Fixed:** `GET /api/parse/{key}` returned 500 for any repository with a detected pattern (D4). Questions returned 500 for repository names containing `__` (D5). A null byte in a path returned 500 (D7). A blank question was sent to the model and ran past 20 s (D8).
- **Open, minor:** an unknown `status` filter on `/api/jobs` is ignored, and an unknown job is reported as an unknown repository.
- Job claims are per stage. Fetching or deleting a repository while another stage runs on it was not tested.

## 14. Security

**In place for local use:** loopback-only ports, origin and host checks, token-protected deletion (disabled by default), secret masking in shown source, no unsafe HTML or shell calls found, and no real credentials found by a pattern search of the project files. Matches were planted test values.

**Fixed (D9):** the storage step would write a file outside the repository folder if a path contained `..`. GitHub normally rejects such repositories, so this was a missing second barrier, not a known open attack.

**Open (D11):** deleting a repository leaves older copies from earlier fetches on disk. They stay readable through the API.

**Blockers for hosting:**

1. No login or per-user separation. Anyone who can reach the server can read every analysed repository.
2. No per-user limits on analysis or model use.
3. Jobs run inside the web process, so a restart interrupts them.
4. The backend container runs as root.

## 15. Docker and platforms

**Blocked.** Docker Desktop was not running. It was not started, because only 1.3 to 3.2 GB of memory was free. By reading only: ports are bound to loopback, the containers have no health check, and Compose needs `codeautopsy/.env` to exist. Only Windows was tested.

## 16. Performance

| Case | Result |
|---|---|
| `itsdangerous` (21 files, 214 chunks) | Fetch 6 s, parse 1 s, index 25 s |
| 20 synthetic files, 100 chunks | Parse 0.9 s, index 9.4 s, 645 MB |
| 150 synthetic files, 750 chunks | Parse 6.2 s, index 26.9 s, 692 MB |
| One file with 4,000 functions | Parse 23.7 s |

Large Python files are slow because a syntax query is compiled again for every function. That was 71% of the time in the 2,000-function profile. Repositories larger than 150 files were not indexed in this audit.

## 17. Defect log

| ID | Severity | Defect | Status |
|---|---|---|---|
| D1 | P2 | Deleted and changed code stays searchable after a new fetch | Fixed |
| D2 | P2 | Incremental indexing drops unchanged files from keyword search | Fixed |
| D3 | P2 | Only one of several identical files is indexed | Fixed |
| D4 | P2 | `GET /api/parse/{key}` returns 500 when a pattern is detected | Fixed |
| D5 | P2 | Every question fails for repository names containing `__` | Fixed |
| D6 | P3 | No supported source: unclear error that shows a local path | Fixed |
| D7 | P3 | Null byte in a source path returns 500 | Fixed |
| D8 | P3 | Blank question is sent to the model | Fixed |
| D9 | P2 | Storage accepts `..` in repository file paths | Fixed |
| D10 | P2 | Another branch or commit silently shows the first analysis | Open |
| D11 | P2 | Deletion leaves older copies on disk, still readable | Open |
| D12 | P3 | Health check says `ok` without a usable model | Open |
| D13 | P3 | Files differing only in case show the wrong content on Windows | Open |
| D14 | P2 | C++ methods inside class bodies are not indexed | Open |
| D15 | P3 | TypeScript abstract classes, Java records and enum methods are incomplete | Open |
| D16 | P3 | Detected patterns never reach the model prompt (found by reading the code) | Open |
| D17 | P3 | Two tests depend on GitHub's hourly limit | Open |
| D18 | P3 | Large Python files parse slowly | Open |

The open defects were not fixed because they change behaviour, stored analysis results or the inputs of the published evaluations. That goes beyond a narrow fix.

**Existing analyses:** repositories analysed before these fixes keep their old index. Analyse them again with a forced refresh to benefit from D1 to D3.

## 18. Regression tests added

`codeautopsy/tests/test_index_consistency.py` has 16 tests. On the original code 14 fail; the other two are extra path variants that were already safe. All 16 pass on the fixed code.

Changed files, all under `codeautopsy/`: `parsing/parse_orchestrator.py`, `chunking/chunk_orchestrator.py`, `ingestion/storage.py`, `api/routers/parse.py`, `api/routers/qa.py`, `api/source_window.py`, `api/models/requests.py`.

## 19. Scorecard

| # | Category | Score | Reason | Biggest limitation |
|---|---|---|---|---|
| 1 | Product completeness and clarity | 8 | Two clear screens; the whole journey works | Home page still advertises older names and features |
| 2 | Core user experience | 8 | 73 of 73 journey checks; clear error states | Answers take about 13 s |
| 3 | Ingestion and parsing | 7 | Robust with damaged and hostile input | D10, D14 |
| 4 | Indexing and retrieval | 7 | Consistent after the fixes; right code usually found | Serious index defects existed until this audit |
| 5 | Answer correctness | 6 | 82% right main point; 3 of 3 refusals | Wrong details in 7 of 18 right answers |
| 6 | Citations and navigation | 8 | 102 of 102 valid; exact lines highlighted | Many sources are only loosely related |
| 7 | Evaluation method | 7 | Labelled sets and stated limits | Self-reviewed and small |
| 8 | Reliability and recovery | 7 | Useful fallback without a model | One failed status poll fails a stage (by reading) |
| 9 | Security and privacy (local) | 8 | Origin, host and path checks hold | D11, third-party fonts |
| 10 | Performance | 7 | Linear scaling, about 690 MB | Slow on very large files |
| 11 | Code quality | 7 | Well-commented modules, clean type check | Unused older paths; 11 lint problems |
| 12 | Tests | 8 | Over 1,300 tests with protected real data | No frontend unit tests |
| 13 | Documentation and setup | 6 | Extensive and mostly candid | Root README is out of date |
| 14 | Local demo readiness | 8 | Repeatable journey | Needs Ollama set up first |
| 15 | Deployment readiness | Private 4, public 2 | Safe defaults for loopback | No login |

**Local Portfolio Score**

| Part | Weight | Score | Points |
|---|---|---|---|
| Product and user experience (1, 2) | 10% | 8 | 0.80 |
| Ingestion and code understanding (3) | 15% | 7 | 1.05 |
| RAG and retrieval (4) | 15% | 7 | 1.05 |
| Answer correctness (5) | 20% | 6 | 1.20 |
| Citations (6) | 10% | 8 | 0.80 |
| Reliability and testing (8, 12) | 15% | 7.5 | 1.13 |
| Security for local use (9) | 5% | 8 | 0.40 |
| Documentation and demo (13, 14) | 10% | 7 | 0.70 |
| **Total** | | | **7.1** |

## 20. Readiness

- **Local single-user demo: 8 / 10, ready.** Use a Python repository, prefer standalone questions, and say that details need checking against the source.
- **Private hosted demo: 4 / 10, not ready.** It needs a login in front, D11 fixed, and a tested container.
- **Public multi-user service: 2 / 10, not ready.** It needs accounts, separation between users, limits and a separate job worker. That would be a new project phase.

## 21. Recommendations

**Must fix before a local demo:** nothing in the code. Analyse the demo repository again so its index is rebuilt.

| When | Change | Why, and evidence | Smallest change | Effort | New milestone |
|---|---|---|---|---|---|
| Before private hosting | Require a login | Every repository is readable by anyone who can connect (section 14) | Authenticating reverse proxy | Medium | Yes |
| Before private hosting | Delete older copies too | D11 | Remove matching dated folders on delete | Low | No |
| Before private hosting | Build and run the containers | Blocked here (section 15) | One recorded run, a non-root user and a health check | Medium | No |
| Before public deployment | Accounts, separation, limits, job worker | Section 14 | None that is small | High | Yes |
| Later, first | Handle branch and commit links | D10: wrong code without a warning | Say which commit is shown and offer a refresh | Low | No |
| Later | Index C++ inline methods, abstract classes, records | D14, D15 | Extend three parser queries, raise the parser version, repeat the benchmarks | Medium | No |
| Later | Update the root README | Its setup command `source venv/activate` does not work, and it describes an older product | Use the existing draft | Low | No |
| Later | Report model status in the health check | D12 | Add one field | Low | No |
| Later | Mark the two GitHub tests as network tests | D17 | Skip them when the limit is used up | Low | No |
| Later | Host fonts locally | Section 12 | Bundle the font files | Low | No |
| Later | Update development tools | 19 advisories, none in production code | Planned Vite update | Medium | No |

**Do not build:** agents, fine-tuning, knowledge graphs, more model providers, or a reranker. Nothing measured here shows a need for them.

## 22. Not run, and why

| Test | Reason |
|---|---|
| Docker build and run | Daemon not running; too little free memory |
| Clean install | Needs large downloads |
| `pip-audit` | Not installed, and installing it would change the environment |
| macOS, Linux, other browsers, screen readers | Not available |
| Gemini and Groq answers | No keys, and paid calls were excluded |
| `qwen2.5:7b` | It does not fit in 4 GB of graphics memory; the project's evaluation uses 3b |
| Answer evaluation on a second repository | The GitHub limit was used up |
| Retrieval benchmark | Not repeated |
| Large real repositories, long-running stability | Not tested |
| Killing the server during a job | Not tested |

## 23. Git status

Branch `main`, HEAD `6facc898050623a4ce87b289e073d7aeafca718f`, unchanged. Nothing was staged, committed, stashed or pushed, and the git index is byte-identical to the start. All earlier uncommitted work is preserved. This audit changed the seven files in section 18 and added one test file and this report.

## 24. Protected files

All 457 project files were hashed before testing. The 450 files outside section 18 are identical, including the root README, the home page, the evaluation datasets, results and review files, and the data folder. The test suite's own guard recorded no attempted writes to the real data folder.

## 25. Processes and temporary files

- Every server, browser and test process started by this audit was stopped. Ollama and all other programs that were already running were left alone.
- Scratch files remain in `C:\Users\dhruv\AppData\Local\Temp\claude\s\924809272837\scratchpad`: logs, screenshots, evaluation answers, and copies of the project. They can be deleted.
- Browser profile folders named `ca-*` remain in the Windows temporary folder. Some come from earlier sessions, so none were removed.

## 26. Second round: fixes, new measurements and new score

**Local Portfolio Score: 7.4 / 10 (was 7.1).** The goal of this round was 9. It was not reached, because answers did not become measurably more correct.

### Defects from section 17

| ID | Result |
|---|---|
| D10 | Fixed: a link to another branch or commit fetches that version |
| D11 | Fixed: deleting a repository also removes older copies |
| D12 | Fixed: the health check reports whether the answer model is ready |
| D13 | Fixed: on Windows, a file whose name differs from another only in case is skipped with a stated reason, so the wrong content is not shown |
| D14, D15 | Fixed: inline C++ methods, abstract classes, records and assigned JavaScript functions are found |
| D16 | Fixed: detected patterns reach the model |
| D17 | Fixed: the two GitHub tests are skipped when the hourly limit is used up |
| D18 | Improved: a file with 4,000 functions parses in 6.1 s instead of 22.7 s; the time still grows faster than the file |

Also fixed: one lost status request no longer fails an analysis; the support check no longer replaces some correct answers with a refusal; a constant named in a question is looked up. The frontend has 10 unit tests and no lint errors.

### Answers on repositories not used for tuning

The questions and expected answers were written and hashed before any version answered. The same author wrote and graded them, so treat them as an indication. "Right" means the main point is right; some right answers still contain a wrong detail.

| Set | Repositories | Old code | New code | New code, `qwen2.5:7b` |
|---|---|---|---|---|
| 1 | python-dotenv, ky, cxxopts | 20 / 32 | 22 / 32 | not run |
| 2 | cachetools, p-queue, go-cache | 24 / 30 | 23 / 30 | not graded: used to choose a candidate |
| 3 | tenacity, path-to-regexp, gorilla/mux | 27 / 30 | 28 / 30 | 28 / 30 |
| All | | 71 / 92 (77%) | 73 / 92 (79%) | |

- The difference of two answers is within chance. **There is no evidence that answers are more correct than before.**
- "New code" was improved between the sets, so only set 3 measures the final version.
- Answers are faster: median 6.9 s against 9.8 s on set 3.
- The 7B model looked better on the used questions of set 2 (about 27 of 30) but not on set 3. It took 22.5 s, partly because tests ran at the same time. It is not the default.
- Typical remaining errors: "Yes" in front of an explanation that means "No", and details taken from a neighbouring function. The needed code was usually in the prompt.

### Checks on the final code

| Check | Result |
|---|---|
| Backend suite | 1,402 of 1,403 pass after two conversation tests were updated for a renamed prompt heading and rerun |
| The one failure | `test_labelled_precision_and_recall[routes]`: the parser now finds the handler `exports.list`, and the label still records it as not found. The label was not changed |
| Frontend | 10 unit tests, type check, lint and build pass |
| Browser journey with a real model | 73 of 73 |
| Report page check | 51 of 51 |
| Docker | Compose file is valid; images were not built |

### Score

| Part | Weight | Before | Now | Reason |
|---|---|---|---|---|
| Product and user experience | 10% | 8 | 8 | Faster, but the home page still names older features |
| Ingestion and code understanding | 15% | 7 | 8 | D10, D13, D14 and D15 fixed |
| RAG and retrieval | 15% | 7 | 7 | No new retrieval measurement |
| Answer correctness | 20% | 6 | 6 | No measurable gain |
| Citations | 10% | 8 | 8 | Unchanged |
| Reliability and testing | 15% | 7.5 | 8 | Lost requests tolerated, frontend unit tests added |
| Security for local use | 5% | 8 | 8 | D11 fixed; the third-party font remains |
| Documentation and demo | 10% | 7 | 7 | The root README is still out of date |
| **Total** | | **7.1** | **7.4** | |

**What would raise it most:** a stronger answer model, measured on a new question set; then the root README, the home page text and a tested container. Hosting still needs a login.
