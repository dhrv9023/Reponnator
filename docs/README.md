# Documentation

**Start here: open [site/index.html](site/index.html) in a browser** (download the project first; GitHub shows only its source). It contains the first three documents below, a search, and a list of every source file.

| Document | For |
|---|---|
| [EXPLAIN_IT.md](EXPLAIN_IT.md) | understanding the project the first time, and explaining it to others |
| [COMPLETE_GUIDE.md](COMPLETE_GUIDE.md) | everything in detail: architecture, techniques, features, results, limits |
| [THE_FULL_STORY.md](THE_FULL_STORY.md) | how it came about, from May 2026 to version 1.0 |
| [DEVELOPMENT_GUIDE.md](DEVELOPMENT_GUIDE.md) | setup, settings, tests, browser checks |
| [SECURITY.md](SECURITY.md) | risks, API keys, what leaves the computer |
| [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md) | Docker, requirements, what blocks a server |
| [REMAINING_CORRECTNESS_ISSUES.md](REMAINING_CORRECTNESS_ISSUES.md) | known wrong answers and why |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | showing the project in four minutes |

Plans, audits, benchmarks and detailed references from the time of building are in [project-records/](../project-records/README.md).

**Changing the website:** edit `EXPLAIN_IT.md`, `COMPLETE_GUIDE.md` or `THE_FULL_STORY.md`, then run `codeautopsy/venv/Scripts/python.exe docs/site/build.py` from the project folder. It rebuilds the website from these texts and the source code. Do not edit `site/index.html` by hand.
