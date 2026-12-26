# The full story: from the first idea to version 1.0

How CodeAutopsy came to be, in order: what was wanted, what was built, what broke, what was measured, what was thrown away. It covers May to December 2026.

**Where this comes from.** Every date, number and error below is taken from a record: the Git history, the documents of the first version, the reports in `project-records/`, and the final report of each work session in December. Nothing is reconstructed from memory.

**Two honest notes.**

- The work was done by the owner of the project together with an AI assistant (Claude). The owner set the goals, made the decisions and tested the app. In December the assistant did most of the coding, testing and grading of answers. Where this story says "we", it means both.
- The records are uneven. May and June are known only from the documents written then. From July to November there are only commits. December is recorded step by step, so it fills most of this story.

## The story in one page

| When | What happened | What it left behind |
|---|---|---|
| May 2026 | Fetching, parsing, cutting and embedding code; a first dashboard | 129 tests, a pipeline that ends in a vector database |
| 3 July | First commit: 8 phases, 177 files | Questions, a diagram, an agent and a cinematic "story" of a repository |
| 30 July to 18 August | Interface work, a job store on disk, a second generation of search code | The guard, the caches and the hybrid search |
| 13 November | Stories described the wrong project | READMEs are read; the app runs on Windows |
| 6 December | Repair and measurement | Empty graphs fixed; calls resolved by the rules of the language |
| 14 December | Evidence and blueprint | Facts with file, line and rule, tied to one commit |
| 17 to 18 December | Structure views and a report made from facts | The free storytelling is gone |
| 19 to 20 December | A second look: security, tests, search quality | 5 serious defects fixed; the reranker is switched off after measuring |
| 21 December | A first complete product journey | Submit, wait, read, ask, check the source |
| 22 to 23 December | The first real language model | Numbers mixed up by the model; a check that catches it |
| 24 to 25 December | Interface redesign, then simplification to two main pages | Overview and Ask your codebase |
| 25 December | Reliability, release tests, an audit | Route errors, Linux, Docker and concurrency fixed; a score of 7.1 of 10 |
| 25 to 26 December | "Make it at least 9 of 10" | 7.4, and the reasons why not 9 |
| 26 December | Why are answers wrong? | A better local model, a benchmark against a cloud model, closure, version 1.0 |

<!-- figure: tests -->

## Chapter 1: The idea and the first pipeline (May 2026)

### The idea

Paste the address of any public GitHub repository and get its architecture back: as a diagram, as a story, and as a chat that answers questions. The project carried two names. **CodeAutopsy** was the machine that takes a repository apart. **Repponator** was the narrator that writes about it.

The plan had phases, and each one had to leave files on the disk that the next one could read. That decision survived everything that came later. Even today you can open the result of every step as JSON.

### Phase 1: get the code

- A parser for GitHub addresses, including the short form `owner/repo`.
- A client around PyGithub with a token, repeated attempts and growing waits.
- A filter for `node_modules`, builds and binaries, with limits of 500 KB per file and 50 MB per repository. Both limits are unchanged in version 1.0.
- Language detection per file.
- Storage under `data/repos/owner__repo/` with a `manifest.json`.

**Result:** 60 of 60 tests.

### Phase 2: understand the structure

- Tree-sitter parsers for eight kinds of source, and regular expressions for everything else.
- A map of imports between files, with a search for circles.
- A call graph, an entry point finder with a scoring model, and a detector for eight architecture patterns.
- A limit on the time for one file, built with an operating system signal called `SIGALRM`. **Remember this one. It comes back seven months later.**

The first real repository was `pallets/itsdangerous`, a small Python library that signs data. It became the guinea pig of the whole project: 15 files in 0.4 seconds, 119 functions, 29 classes, 259 calls.

**Result:** 46 of 46 tests.

### Phase 3: make it searchable

Five kinds of chunk (function, method, class summary, file summary, import context), the embedding model `all-MiniLM-L6-v2`, and ChromaDB. For itsdangerous that gave 201 chunks with 22,029 tokens in 12.4 seconds.

**Result:** 23 of 23 tests. The same embedding model and the same database are used today.

### A dashboard with a film

The first interface was meant to impress: a video background that moved with the mouse, a typewriter effect, a console that looked like a terminal and showed progress. **That progress was simulated.** It looked good and said nothing true. It took until 21 December to remove the last invented percentage.

## Chapter 2: The first public version (3 July 2026)

At 13:24 on 3 July the first commit was made: 177 files and 41,714 lines. By then there were eight phases.

| Phase | Content |
|---|---|
| 1 | Fetch a repository |
| 2 | Parse it |
| 3 | Cut and embed it |
| 4 | Answer questions: keyword and vector search, with Groq (`llama-3.3-70b`) or Gemini 2.5 Pro |
| 5 | An agent built with LangGraph that walks the call graph |
| 6 | A Mermaid diagram |
| 7 | The Repponator story in seven sections |
| 8 | A web interface to all of it, with jobs held in memory |

The story had sections named *Origin Story*, *Founding Metaphor* and *Verdict*, and gave files poetic titles such as "The Signatory". It was charming, and it had a problem that nobody had noticed yet: **no part of it could be checked.**

### Fifteen commits in one afternoon

| Time | What | Why |
|---|---|---|
| 13:24 | The first commit | |
| 13:30 | A graph in memory instead of one database request per function | Neighbours were too slow |
| 14:23 | A README of 323 lines | |
| 14:34 | 31 files with 8,614 lines removed | Internal notes do not belong in a public repository |
| 14:47 to 14:54 | Three repairs of `start.sh` | It used the wrong Python, then a broken `pip` |
| 15:23 | Package versions of LangGraph and LangChain changed | They excluded each other |
| 16:34 | The story also receives the description and all languages | It had described only part of a project |
| 16:36 | The prompt asks for backend logic before the landing page | Stories talked about the marketing page |
| 16:45 | An example about audio classification removed from the prompt | It leaked into stories about other projects |
| 16:45 | Broken JSON from the model is asked for again | Stories failed at random |

Three of the last four are the same lesson in different clothes: **the model writes about whatever is in the prompt, not about what is true.** Adding rules to the prompt helped each time, and never for long.

## Chapter 3: A quiet summer (30 July to 18 August)

There are no reports from this time, only three commits with short names.

| Date | Commit | What changed |
|---|---|---|
| 30 July | "new change" | 22 files: diagram, navigation, the top of the story page |
| 1 August | "review_1" | The job manager was written again and now stores jobs in SQLite, so they survive a restart. A time limit for the parser, a sample `.env`, tests for the story |
| 18 August | "changes" | 36 files, 7,595 new lines |

The commit of 18 August is the quiet turning point of the search part. It added most of what a textbook on RAG recommends: hybrid search with rank fusion, a cross-encoder for reranking, compression of the context, two cache levels, a router between models, a prompt engine and a guard against invented answers. It also added a first set of evaluation questions.

It looked complete. In December it turned out that several of these parts did nothing, did the wrong thing, or made results worse. **Nobody had measured them.**

## Chapter 4: Stories about the wrong project (13 November)

Stories sometimes described a different kind of project from the one analysed. The cause was found in two places:

1. The filter threw away README files and package manifests, because they are not source code. So the model never saw the one text that says what a project is for.
2. The code that builds the context read a field that no other code ever wrote.

The fix made the README the authority on purpose, and added a value for how sure the program is about it.

The same commit made the project run on Windows, where it had never been used:

| Problem on Windows | Repair |
|---|---|
| ChromaDB had no ready package for the installed version | Moved to 1.0.20 |
| A log file stayed open, so folders could not be renamed | The log is closed |
| Certificates of the system were not used | TLS uses the store of the operating system |
| Gemini returned empty answers | Its hidden "thinking" used up the token limit, so extra room was added |
| Long jobs blocked every other request | They moved off the main event loop |

## Chapter 5: Stop building, start measuring (6 December)

December began with a new rule: before anything is improved, find out whether it works.

### Phase 0: three readers, one writer, no agreement

The parser writes `call_graph.json`. Two graph loaders and the tools of the agent read it. **Each of them expected another layout than the one written.** The loaders built an empty graph without a word, and the tools crashed. So "graph expansion", a feature of the README, had never added a single function.

The repair was one adapter that everybody uses. The lesson became a test rule that is still in force: *test data has to come from the real producer.* The old tests had passed because each used a hand-written file in the layout that its reader expected.

### Phase 1A: how good is it?

For the first time somebody counted how many calls could be linked to a definition:

| Repository | Linked calls |
|---|---|
| itsdangerous | 69 of 259 (26.6 %) |
| CodeAutopsy itself | 988 of 4,040 (24.5 %) |

The evaluation had a flaw of its own: a question without a known right answer got full marks. It was changed to **"no ground truth, no score"**. An empty test must never look like a good one.

### Phase 1B: what does this call mean?

The old rule was simple: if somewhere in the repository there is a function with this name, link it. So `obj.append()` was linked to any method called `append`.

The new resolver follows Python: parameters, nested functions, the same module, imports, star imports, built-ins. It writes down which rule it used, and says "ambiguous" or "unresolved" instead of guessing.

| | Before | After |
|---|---|---|
| itsdangerous | 69 of 259 | 110 of 262 (42.0 %) |
| CodeAutopsy | 988 of 4,040 | 1,361 of 4,263 (31.9 %) |
| Correct links in a labelled example | 64.7 % | 100 % |
| Links found in that example | 42.3 % | 100 % |

A better percentage can hide lost links, so the 36 links that had disappeared were read one by one: 18 had been wrong, 12 were test fixtures, 2 were language protocols, and **4 were real losses**. Of 28 links marked as "inferred", all 28 were right.

Entry points changed in the same way. A file is not an entry point because it is called `main.py`. It needs something in the code that starts a program.

## Chapter 6: Facts instead of impressions (14 December)

### Phase 2: evidence

Six extractors were built, for routes, databases, HTTP calls, messaging, infrastructure and dependencies. Each finding carries file, lines, the rule that found it and a fixed confidence.

All examples written for the tests passed. Then the extractors ran on a real project with 1,173 files, `langchain_community`. **They found 0 of 234 HTTP calls.** A plain text search for `requests.get` showed that they were there. The cause: a file inside that package is itself called `requests.py`, so `import requests` was taken for that file and not for the library. CodeAutopsy has a file with that name too. No example had such a case, because the same mind had written the extractor and the examples. After the fix: 234 of 234.

A similar find from the same day: ChromaDB registers routes with a function instead of a decorator. After the fix, 47 of 49 were found instead of 0.

Then 70 findings were read by hand. One was wrong. Along the way the extractor also found that the browser called Groq directly, with a key. That was noted, and it was fixed five days later.

| First run on labelled examples | Precision | Recall |
|---|---|---|
| Routes | 0.933 | 0.824 |
| Databases | 0.952 | 0.952 |

### Phase 3: one version, one document

Until now, files were downloaded by the name of a branch. If somebody pushed in between, half of the files came from another version, and nobody could tell. Now the branch is turned into a commit once, and every file is checked against the hash that Git lists.

Then all facts were joined into one document, the **RepoBlueprint**. A relationship without evidence is an error, and the document is not written.

An independent script checked the imports with Python's own parser and found **19 wrong ones**. Empty `__init__.py` files had been skipped at download, so folders did not look like packages, and `import redis` pointed to a file of the project called `redis.py`. For the largest test project the blueprint grew to 12 MB, mostly evidence.

## Chapter 7: Diagrams that do not lie, and a report made of facts (17 to 18 December)

### Phase 4: the structure views

Four views were drawn from the blueprint: components, context, request flow and deployment. No diagram library was used. In Mermaid, names from a repository become part of the diagram language, so a hostile repository could inject something.

All data tests passed. Then somebody looked at the picture: **arrows ran behind boxes.** An arrow from A to C that passes behind B looks like two arrows. The diagram showed a connection that did not exist, although all data was right. The layout was changed, and "look at the picture" became a rule.

| Check | Result |
|---|---|
| Eight labelled diagrams | 36 of 36 arrows, 44 of 45 boxes |
| In the browser | 108 checks passed |

### Phase 5: the end of the metaphor

The story engine was replaced. The new order is strict:

1. Code writes numbered facts from the blueprint.
2. The model writes sentences and must name the facts behind each.
3. Code checks names, numbers and forbidden language.
4. A second call to the model checks whether the facts support the sentence.

The old way had been to write first and to look for sources afterwards. That finds a "source" for almost any sentence.

The first run with a real cloud model, Gemini 2.5 Flash, took place on 18 December. The checker was given two claims that were wrong on purpose, and called them "partially supported". Since then, a partly supported claim is removed.

At 12:35 all of this was committed: 164 files, 27,027 new lines. The commit is called "commit before reset". It stayed the last commit for eight days. **Everything from here to version 1.0 was built on top of it without a commit**, so every session had to prove at its end that it had not damaged earlier work.

## Chapter 8: A fresh pair of eyes (19 to 20 December)

### The setup

The project was set up from nothing on a Windows laptop: Python 3.12 next to a newer version, 240 npm packages, no keys. The first test run: **793 passed, 8 skipped, 4 errors.**

The 4 errors had one cause. The tests expected that somebody had already analysed `itsdangerous`. They now build their own small repository. After that: 799 passed.

Then the app was used like a stranger would use it. That found five problems no test had seen:

| Problem | How bad |
|---|---|
| `DELETE /api/repos/%2E%2E`, without a login, started to delete the whole data folder | It stopped only because Windows had a file open |
| The Groq key was copied into the public JavaScript | Everybody could read it |
| The report page opened blank | One line of CSS pushed the text below the screen |
| Questions never returned sources | The code read a field that did not exist |
| The reranker could put the worst result first | See the next chapter |

### Stabilisation

- Every address part that becomes a folder now goes through one function that accepts only `owner__repo`. The attack tests were run on the old code first: 34 of 48 failed there. All 49 pass now.
- Deletion needs a token of at least 16 characters, and is off without one.
- The help chat calls the backend, and only the backend has the key. A test build with a fake key contained it in 0 files.
- Sources come from the chunks that were found.
- The first real deletion on Windows revealed one more: the log file was open, so half of the folder stayed.

**Result:** 861 tests passed.

### The audit of the report

The next task was to build the evidence-backed report. It turned out that it already existed, from 18 December. So it was checked against the requirements instead:

- 8 skipped tests got their test data in the project, so nothing is skipped any more.
- The Back button did nothing after opening a link directly. Fixed.
- Two start commands listened on the whole network. Now only on this computer.
- Seven small example projects, one of them with a README that lies: it names PostgreSQL, Redis and Kubernetes, and the code uses none of them. The report has to notice, and it does.
- 63 of 63 prepared right and wrong claims were handled as expected. One invented claim still got through ("encrypts every entry"), because only a real model could judge it. That was written down, not hidden.

**Result:** 893 tests, 52 browser checks.

## Chapter 9: The reranker that everybody recommends (20 December)

A reranker is a second model that reads the question and each result together and sorts them again. Every guide on RAG recommends it. Ours had three defects:

1. **It turned the order around.** Scores were divided by the highest one. If all scores are negative, that makes the worst one the largest. For "What stops someone from tampering with a cookie?" the first result was `docs/conf.py`. The right one is `BadSignature`.
2. **Its scores were read as probabilities**, and the app showed "high confidence" for them. They are not probabilities.
3. **It read only the first 512 characters** of each chunk.

All of it was repaired, with 38 new tests. Then came the surprise:

| Five known questions | Recall@5 |
|---|---|
| Before the repair | 0.62 |
| After the repair | **0.42** |
| Without the reranker | 0.60 |
| With it, but without the step for variety (MMR) | 0.67 |

**The correct code was worse than the broken code.** The wrong division had stretched the distances between scores, and so had switched off the MMR step by accident. With correct scores, MMR did its work and threw out right results because they resembled each other.

Five questions decide nothing. So a proper test was built: 40 questions about `langchain_community` (1,156 files, 17,912 chunks), 20 to work with and 20 sealed. The rule was written down before the sealed part was opened: *the reranker stays only if its gain is certain at 95 %.*

| Sealed questions (17 with an answer) | Recall@5 | Median time |
|---|---|---|
| Meaning only | 0.47 | 16 ms |
| Keywords only | 0.15 | 26 ms |
| Both merged | 0.47 | 61 ms |
| Merged and reranked | 0.59 | 761 ms |
| Reranked, with variety | 0.53 | 769 ms |
| **New default: merged, with name lookup** | 0.47 | 65 ms |

The gain was 0.12, and its lower limit was exactly 0.00. The rule asked for more than zero. **The reranker was switched off**, although it was probably a little better, because the rule had been made before the result was known. The app became about 13 times faster at searching.

## Chapter 10: Names are not words (20 to 21 December)

The benchmark had shown why keyword search was so weak: it treated `TavilySearchAPIWrapper` as one word. Nobody types that. The new tokenizer keeps the whole name and adds its parts. On the way another defect appeared: questions were turned into small letters *before* names were looked for, which destroyed exactly the pattern that makes a name recognisable.

A second test project was chosen that is not like the first: **Mealie**, a recipe manager with 682 files and 8,725 chunks, and 49 new questions.

| Recall@5, old and new tokenizer | Mealie | LangChain |
|---|---|---|
| Keywords only | 0.24 → 0.37 | 0.23 → 0.53 |
| Merged search | 0.40 → 0.47 | 0.51 → 0.63 |

The reranker was tested again on Mealie and lost again: 0.40 instead of 0.47, and 781 ms instead of 35 ms.

### Checking the checker

Then the questions themselves were reviewed, and the review was uncomfortable. In our own answer key, two references pointed to the wrong line, three answers were probably wrong, and four were incomplete. **16 of 49 were corrected.**

One step deeper came a flaw in the scoring. A summary of a class was counted as if it were the code itself. Without that gift, the result fell from 0.467 to 0.446. Meaning search alone was at 0.45, so the lead was gone.

### More data, worse result

Some answers could never be found, because settings and class fields outside functions were not in the index at all. So 1,223 new chunks were added for them. The best possible result rose from 0.877 to 0.964. The real result **fell** from 0.446 to 0.424, because the new chunks also pushed out good ones. The chunks stayed, since without them some questions cannot be answered at all. The number was written down as it was.

A trace of all 46 references showed where they got lost: 21 never came near the results, 16 of them because they were just outside both lists. One had a funny reason. The word-shortening rule turns "added" into `ad` but leaves "add" as `add`, so a question with "added" never finds `add_middleware`. The fix gained exactly one question. **It is in the code, switched off, because one question proves nothing.**

### The test that never ran

The sealed half of the Mealie questions was never opened. The rule was that a person who had not seen the results must approve the answer key first, and nobody was available. A complete package for such a reviewer was prepared, with all results hidden. Two questions had been used as examples during development, so the code now refuses to count them as sealed. The package is still waiting.

**Result:** 1,040 tests.

## Chapter 11: A product at last (21 December)

By now there was a well-tested engine, and no way through it for a user. The owner changed the direction: no more search research, finish the product.

An inspection of the app as it was:

- The analysis page showed **invented percentages**.
- One failed extra step ruined the whole analysis.
- Opening the analysis page directly started to analyse `itsdangerous` by itself.
- The "sample repositories" on the home page did not exist.
- Questions were impossible if the old diagram was missing.
- A conversation could move from one repository to another.
- After a restart, dead jobs stayed "running" for ever and blocked a new start.

After the milestone there were an overview, a page for questions, four real stages without percentages, a list of real repositories, and a Retry button. The first complete run with the real GitHub found two more that no test could have seen: the development server reserves the word `?url=` and answered 403, and when GitHub slowed down, the commit was lost and with it every link to a source.

**Result:** 1,045 tests. The suite now took 19 minutes.

## Chapter 12: The first real model on this computer (21 to 22 December)

Everything so far had been tested with an invented model that returns prepared text. The next task was to use a real one. It ended after two minutes: **there was no model on the computer.** Ollama was running and empty.

Before anything was downloaded, reading the code gave an important find. If you chose the local model, the *report* respected that. The *questions* did not. They tried Gemini and Groq first if a key was present, for example the key of the help chat. **Private code would have gone to a cloud service although "local" was selected.**

The owner agreed to a download of 4.7 GB (`qwen2.5:7b`) and to the repair.

### What a real model does to a system

| Repository | Files | Time for the report |
|---|---|---|
| itsdangerous | 15 | 259 s |
| microblog | 39 | 297 s |
| healthchecks | 619 | 280 s |

- The model wrote 4.7 tokens a second, because more than half of it ran on the processor.
- Ollama silently cut the prompt at 4,096 tokens, so facts were missing. The size was set to 8,192.
- The limit of 150 seconds was too short. Local models now get 600.
- The first question took 398 seconds on one repository and 410 on another. That was reported as a "cold start". **The report was wrong**, as the next day showed.
- 85 of 85 sources existed.

Then the first 13 claims of the report were read by a person's standard: 6 supported, 6 partly, 1 wrong.

### The sentence with 11 and 4

The wrong one was worth the whole day. The fact said: *"Manifests declare 15 dependencies: 11 declared, 4 imported."* The model wrote that 11 are imported. **Both numbers are in the fact, so the check passed.** And the fact was badly written: "11 declared" meant "declared and never imported".

So numbers now travel with their meaning, as data. A new check, C6b, compares "11 imported" with the stored value for "imported". It can only reject, never approve.

The first version of that check rejected two *correct* claims, among them "8 routes that do **not** reach a system", because it ignored the "not". Both became tests. Replayed on all 84 stored claims, it now rejects 2, both rightly.

### The cold start that was none

The 400 seconds were measured step by step. The model had answered long ago, and then kept writing "suggested questions" until it hit the limit of 2,048 tokens. One line in the prompt ("exactly 2 alternatives, then STOP") changed 398 seconds to 20 and 409 to 35.

Another find of the same day: stored answers were looked up by the first 500 characters of the prompt. Those are the same rules every time. A different question could have received an old answer.

**Result:** 1,105 tests.

## Chapter 13: "No one can understand what is going on" (23 December)

The owner now used the app. First came a start script, `start-test.ps1`. On its first real run it reported that a server had not answered in time, although both were running. It simply had not waited long enough.

Then the owner analysed a real project of their own, with 509 TypeScript files, and it failed. The cause was embarrassing: **the assistant had restarted the servers for a test while that analysis was running.** Since then the script refuses to stop while a job is active, and names it.

Then came the most useful feedback of the project. In the owner's words, the architecture page was something in which *no one can understand what is going on*; it should be *clean and clear, like what file does what*. And the report should sound more confident.

- **The architecture page** was rebuilt. It had opened with a dense graph of 128 KB. Now it opens with a text overview, then application flow, important files, and only then the graph. The overview is 17 KB and takes 23 ms.
- **On the report**, only half of the wish was fulfilled. The wording became clearer ("N statements are backed by the analysis"), but it does not say "confirmed", because that would not be true for a small model.

Then the remaining limits were worked off: the README is quoted word for word instead of summarised, tests can be shown in the file list, and an invented repository with 2,500 files has to work in under 5 seconds.

**Result:** 1,117 tests.

## Chapter 14: Two rounds of design (24 to 25 December)

### Round one: a tool instead of a show

An audit of every screen found 26 problems. The worst ones:

| Problem | Repair |
|---|---|
| The search worked only with a mouse | Full keyboard use |
| No list of repositories; a failed analysis could not be found again | A Repositories page with the real state |
| On a phone nothing said which repository is open | The name is always visible |
| Particles, gradients and five number boxes stood above the first sentence of the report | It reads like a report |
| The help button covered content | Moved to the header |
| Answers showed `**` and backticks as text | Formatted properly |
| "No entry point was established" for projects that have some | The page had read the wrong view |

The main script shrank from 640 KB to 272 KB. The home page was under protection: 146 elements were compared before and after, with **0 differences**.

### Round two: take things away

The same evening came a harder question: *what can go?* A repository now has two main pages, **Overview** and **Ask your codebase**. The map and the long report remain, behind "Go deeper". A source opens in a panel beside the answer.

While the question page was rebuilt, it was tested as a conversation, and broke in several ways:

| Defect | Effect |
|---|---|
| Earlier questions never reached the model | Follow-ups were nonsense |
| The third turn of a conversation crashed | |
| Stored answers crossed between conversations | "How does it work?" got somebody else's "it" |
| "What does this project do?" was refused, with 5 unrelated sources | The README is not in the code index. It is now quoted directly |
| The guard deleted correct sentences | It had compared each sentence with the *beginning* of the context only |

The guard was measured on 39 sentences:

| | Kept, against their own code (more is better) | Kept, against foreign code (fewer is better) |
|---|---|---|
| Before | 23 | 19 |
| After | 27 | 7 |

For daily use the smaller `qwen2.5:3b` was chosen, because it fits the graphics card. 23 real questions gave 75 sources, all real, and a median of 8.9 seconds. One answer had the right source and a wrong detail: it said `/main/follow/<username>`. The code says `/follow/<username>`.

**Result:** 1,186 tests, 70 checks of the whole journey.

## Chapter 15: One wrong route (25 December, morning)

That single wrong route was followed to its cause. The index stores `@bp.route` **without the address in it**. The model had never seen the route and guessed one that looks normal.

The repair became a principle: *search in the simplified index, but show the model the real lines from the file.* That is `exact_source.py`. Three more parts were built that day:

- **`followup.py`** turns "Which route calls it?" into "Which route calls User.follow?". Rules only, from the user's own questions, never from earlier answers, because those can be wrong.
- **`exact_facts.py`** compares names, routes and numbers of an answer with the code.
- **`cancellation.py`** makes Stop real. Before, the browser stopped waiting and the model went on. Now the graphics card falls from 97 % to 0 % within a moment.

| 21 development questions with an answer | Before | After |
|---|---|---|
| Right | 11 | 18 |
| Partly | 3 | 1 |
| Wrong | 4 | 1 |
| Refused although answerable | 3 | 1 |

Seven new questions, asked once: 6 right.

The guard changed its character. It had deleted sentences it could not confirm. On 40 prepared statements that had removed 8 of 26 true ones. Now it deletes nothing. It marks. **The price: false statements stay visible, 11 of 14 with a warning, 3 without.**

One failure stayed. "What does the EmailBackend class do?" was answered with the class below it, and the guard approved every sentence. True sentences about the wrong thing are the hardest error to catch.

**Result:** 1,251 tests. Answers became slower: 9.5 seconds instead of 7.7.

## Chapter 16: Ready to release? (25 December, noon)

This milestone had one question: what would break for somebody else? The answer was: a lot.

| Found | Effect | Since |
|---|---|---|
| **On Linux, macOS and in Docker not a single source file was parsed** | The overview only said "partial" | May |
| `.env.example` held a placeholder as a GitHub token | Everybody who followed the instructions got an error on every analysis | August |
| The container could not reach Ollama | No answers in Docker | |
| Any web page open in the browser could send requests to the app | Foreign pages could start work or read results | |
| Six equal requests at once started five jobs | They destroyed each other's files | |
| When GitHub's hourly limit was used up, the job slept for up to an hour, silently | It looked frozen | May |
| `foo.bar` and `foo_bar` shared one index | Two repositories could mix | |
| Deleting a repository left its vectors | The code stayed on the disk | |

The first one is the signal from May. `SIGALRM` works only in the main thread of a program, and the web server parses in another one. Windows has no such signal, so there the limit was skipped and everything worked. **All tests had passed the whole time**, because tests run in the main thread. For half a year the project would have been useless on a Mac. The limit now works differently, and a test parses in a second thread.

A new set of 29 questions about three repositories: 20 of 25 right, 4 partly, 1 wrong, and 4 of 4 impossible questions refused. All 121 sources existed. The time for a repository with 619 files was 438 seconds, most of it for embeddings.

**Result:** 1,311 tests on Windows. On Linux 1,306 passed, and 1 failed because a model was not installed there.

## Chapter 17: The audit, and the wish for a nine (25 December, evening)

### 7.1 of 10

The next task was an audit that treats every earlier report as a claim, not as proof. It wrote its own test projects in nine languages, sent hostile requests, and asked 25 new questions. It found 18 defects:

| No. | Defect | Fixed |
|---|---|---|
| D1 | Deleted code could still be found after a new download | in the audit |
| D2 | A partial update dropped unchanged files from keyword search | in the audit |
| D3 | Of several equal files only one was indexed | in the audit |
| D4 | A summary request crashed if a pattern was detected | in the audit |
| D5 | Every question failed for repository names that contain `__` | in the audit |
| D6 | "No source files" showed a local path | in the audit |
| D7 | A zero byte in a path gave an error 500 | in the audit |
| D8 | An empty question went to the model | in the audit |
| D9 | Storage accepted `..` in file names | in the audit |
| D10 | A link to another branch silently showed the first analysis | second round |
| D11 | Deletion left older copies | second round |
| D12 | The health check said "ok" without a model | second round |
| D13 | On Windows, `a/u.py` and `A/U.py` were mixed up | second round |
| D14 | C++ methods inside a class were not found | second round |
| D15 | TypeScript abstract classes and Java records were missed | second round |
| D16 | Detected patterns never reached the prompt | second round |
| D17 | Two tests failed when GitHub's limit was used up | second round |
| D18 | Very large Python files were slow | improved, 23 to 6 s |

18 of 22 answerable questions had the right main point, but 7 of those 18 contained a wrong detail. The verdict was 7.1 of 10.

### "Do everything to make it at least 9"

The owner wanted a nine. So the open defects were fixed, answers became faster (6.9 instead of 9.8 seconds), and three sets with 92 new questions about nine repositories were written and sealed.

| | Right main point |
|---|---|
| Old version | 71 of 92 |
| New version | 73 of 92 |

Two more is chance. **The new score was 7.4, not 9**, because correctness carries the most weight, and it had not moved. The bigger model (`qwen2.5:7b`) was tried on the last 30 and did no better.

It would have been easy to write a nine. The report says 7.4 and explains what is missing.

**Result:** 1,402 of 1,403 tests. The one failure was a label in the test data that the improved parser had proved wrong. It was left alone until the owner agreed to change it.

## Chapter 18: Why are the answers wrong? (26 December)

The last big question. No fixes at first, only a trace of all 92 questions through every step: what each search found, what stood in the prompt, what the model wrote, what the guard did.

**The deciding code was in the prompt for 81 of 85 questions. Of 18 failures, 14 had the right code in front of them.** For months the effort had gone into search. The problem was reading. The model overlooked a `not`, took the wrong branch, or began with "Yes" and then explained why not.

The trace also found a defect that explains a lot of earlier confusion. Neighbours from the call graph came out of a Python *set*, and its order changes with every start of the program. **The same question could get different code after a restart.** For 18 of 24 questions it did. Every small difference measured before that day may have been partly noise.

### Thirteen experiments

One change at a time, with the rule for success written down first.

| No. | Idea | Outcome |
|---|---|---|
| E1 | Neighbours in a fixed order | kept: 30 of 30 prompts now equal after a restart |
| E2 | Compare every vector instead of an approximate index | kept: the best match had been lost once |
| E3 | No invented sample code for the search (HyDE) | kept off: equally good, 2 seconds faster |
| E4 | Everyday words no longer start a graph search | kept: 1,048 chunks became 743 |
| E5 | "Begin with yes or no" only for such questions | kept: 80 to 82 right |
| E6 | Look up constants more often | revised: it brought unrelated ones |
| E6b | The same, only for questions about settings | kept |
| E7 | Sort sources by shared words, show five | revised: lost some |
| E7b | Combine two orders, show five | kept |
| E8 | Let the model copy the deciding line first | **rejected:** it invented code |
| E9 | Fewer tests in the prompt | not pursued on its own |
| E10 | Another local model | `phi4-mini` recommended, `granite4:3b` rejected |
| E11 | No ready-made refusal in the prompt | kept: the model had used it as an easy way out |
| E12 | 15 results if the question names no code, at most 2 tests | kept |
| E13 | The guard warns instead of replacing | kept: 15 of 17 hidden answers came back |

### Four sealed sets

On the known questions the result rose from 74 to 82 of 92. Then the first sealed set was opened, 54 questions about four new repositories: **31 right before, 31 right after.** Nothing gained.

One sealed set had been planned. It became four, because each result showed a new cause, and a set that has guided a decision can no longer test it. In the end, with the same model on 144 new questions: **80 right with the old code, 81 with the new.**

What did help was another model.

| Last sealed set, 45 questions | Right | Partly | Wrong |
|---|---|---|---|
| The old project with `qwen2.5:3b` | 26 | 6 | 13 |
| The new code with `qwen2.5:3b` | 24 | 9 | 12 |
| **The new code with `phi4-mini`** | **30** | 4 | 11 |

There is a stain on this result, and it is recorded: `phi4-mini` had *missed* the first rule set for it (3 more right answers were required, it got 1). A second rule was written before the last set, and it passed that one. So the last set is the clean part of the evidence: 30 against 24.

Looking at 652 stored answers, the guard had replaced 23 with a refusal. **10 of them were right.** It had been protecting users from correct answers.

On the same day the owner approved three things that had waited: the wrong test label was corrected, the README was replaced (the old one is kept), and the Docker images were built and tested.

**Result:** 1,427 tests.

## Chapter 19: A look at the cloud (26 December, afternoon)

How much better would a large model be? The same 45 prompts, saved to the last character, went to a cloud model, with the owner's key and consent. All of them are public code.

The first candidate, Gemini Helium, stopped after 11 answers: the free key allowed 20 requests a day. `gemini-3.5-flash-lite` finished.

| | Gemini 3.5 Flash-Lite | `phi4-mini`, local |
|---|---|---|
| Right / partly / wrong | **40** / 3 / 2 | 30 / 4 / 11 |
| Answers with a false statement | 3 | 9 |
| Median model time | 1.2 s | 4.7 s |
| Cost of 1,000 questions | about 0.91 US dollars | none |

Gemini alone was right on 13 questions, `phi4-mini` alone on 3. That is unlikely to be chance (p = 0.02). But two of the local errors were made by *our guard*, which had removed right answers. Without it the result is 40 to 32, and then chance cannot be excluded (p = 0.08).

**The decision:** the local model stays the default. The project's promise is that code stays on the computer, and that is worth more than ten answers. Gemini became an option.

## Chapter 20: Closing the project (26 December, evening)

The last milestone had a clear order: fix the defects that matter, freeze everything else. The search through the code for one last time found these:

| Defect | What it meant |
|---|---|
| If the cloud model failed, the question went on to **another company** without a word | Now only the chosen model is asked |
| The setting `GEMINI_MODEL` had no effect | The default is local, and settings are read in one place |
| No notice before code leaves the computer | The app asks first, and the server refuses without consent (status 428) |
| ChromaDB sent usage statistics to an outside company at every start | Found by blocking the network. Switched off |
| The guard hid right answers with a status number: the code says `http.StatusOK`, the answer says 200 | It knows both now |
| "The two" and "And Run?" were not understood | Two new rules for follow-ups |
| `60 * 24 * 7` was masked as if it were a password | Arithmetic is shown |
| The command line ignored the `.env` file | It reads it |

A last set of 17 questions was asked in the running app: 13 right, 3 partly, 1 wrong. A question from before was asked again, about `AbortError` in p-retry. `phi4-mini` answered it wrong, again. It is in the list of known errors. No special rule was added for it, because a rule for one question only makes the test look better.

Then the documents were sorted, the help texts corrected, and everything was checked one last time:

| Check | Result |
|---|---|
| Backend tests | 1,501 passed, 0 failed, 0 skipped |
| Browser | 78 and 51 checks passed |
| Frontend | 10 unit tests, no lint errors for the first time |
| Docker | Analysis, questions, model off and on again, restart |

Real answers from Gemini *through the app* were never tested. The key used for the benchmark had been shared in a chat, so it counted as exposed and was not used again. The report says "blocked", not "works".

**At 18:11 on 26 December 2026 the owner committed 339 files as version 1.0.** At 18:39 followed the first version of the guide and this site. This story was added afterwards, on request: the first guide was too short.

## What was thrown away

Things that were built, sometimes with much effort, and are gone or switched off:

| What | Why |
|---|---|
| The video dashboard with simulated progress | It showed things that were not true |
| Origin story, founding metaphor, poetic titles | Could not be checked |
| Mermaid as the main diagram | Unverified links, risk of injected markup |
| Linking calls by equal names | Half of the vanished links had been wrong |
| Reranker and MMR | No certain gain, 13 times slower |
| HyDE | Equally good without it |
| One persona and prompt per kind of question | Because of upper and lower case it had never been used. Its examples named functions that do not exist |
| "High confidence" | Nothing in the program can justify that word |
| Deleting unconfirmed sentences | Removed true ones |
| The second cloud model as a safety net | Sent code to a company nobody had chosen |
| Copying the deciding line first | The model invented code |
| `granite4:3b` | At least 12 wrong answers, and invented code |

## What we would tell ourselves in May

1. **Look at the output with your own eyes.** Empty graphs, arrows behind boxes and a parser that read nothing all passed the tests.
2. **Test on something you did not write.** 0 of 234 HTTP calls.
3. **Run it on another system early.** The error from May was found in December.
4. **Do not trust an improvement on questions you know.** 82 of 92 on known ones, 31 of 54 on new ones.
5. **Find out whether the model saw the code before you improve the search.** It would have saved weeks.
6. **Write the rule before the result.** Otherwise every result is a success.
7. **More rules in the prompt do not make a small model smarter.** Another model does.
8. **A check that deletes is dangerous.** It has to be right more often than the thing it checks.
9. **Remove what you cannot show to be useful**, even if everybody recommends it.
10. **Write down what failed.** Most of this story comes from such notes.

## Every commit

| Commit | Date | Message | Size |
|---|---|---|---|
| `f2a42ca` | 3 July 13:24 | feat: initial commit | 177 files, +41,714 |
| `02503c6` | 3 July 13:29 | first commit | |
| `3f38901` | 3 July 13:30 | feat: knowledge graph + hero positioning improvements | |
| `8fc33af` | 3 July 14:23 | docs: add comprehensive README.md | |
| `6803b3d` | 3 July 14:26 | second commit | |
| `10fd6f8` | 3 July 14:34 | chore: remove unnecessary files | 31 files, −8,614 |
| `68cb535` | 3 July 14:47 | chore: ignore docs_interview/ directory | |
| `1ab8803` | 3 July 14:49 | chore: upgrade start.sh for robust dev server orchestration | |
| `9190ba5` | 3 July 14:50 | fix: run local venv python and pip directly in start.sh | |
| `16064c7` | 3 July 14:54 | fix: use python -m pip to avoid broken pip shebang in venv | |
| `db5bfa5` | 3 July 15:23 | fix: resolve python package dependency conflicts | |
| `547a229` | 3 July 16:34 | fix: pass repo description and polyglot language breakdowns | |
| `96f7bbb` | 3 July 16:36 | fix: instruct Repponator LLM to prioritize core backend domain logic | |
| `607b372` | 3 July 16:45 | fix: make prompt template generic | |
| `00c9f96` | 3 July 16:45 | fix: add automatic JSON parsing retry handler | |
| `e4c321b` | 30 July 21:09 | new change | 22 files |
| `f4d2e38` | 1 August 21:39 | review_1 | 8 files, +1,447 |
| `920af82` | 18 August 22:40 | changes | 36 files, +7,595 |
| `81f5e84` | 13 November 23:34 | Ground architectural stories in the repo's README and fix Windows/runtime blockers | 32 files, +1,226 |
| `6facc89` | 18 December 12:35 | commit before reset | 164 files, +27,027 |
| `2ccbcdf` | 26 December 18:11 | CodeAutopsy v1.0: local-first codebase Q&A with checkable sources | 339 files, +269,442 |
| `9c107ae` | 26 December 18:39 | Add complete guide and documentation site, move old records | |

The large number for version 1.0 is mostly evaluation data: questions, traces, saved prompts and answers.
