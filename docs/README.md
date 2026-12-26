# Documentation

**Start here: [COMPLETE_GUIDE.md](COMPLETE_GUIDE.md).** It explains the whole project: architecture, techniques, every feature, results and limits. The same text as a website: open [site/index.html](site/index.html) in a browser (download the project first; GitHub shows only its source).

| Document | For |
|---|---|
| [COMPLETE_GUIDE.md](COMPLETE_GUIDE.md) | everything, in one place |
| [DEVELOPMENT_GUIDE.md](DEVELOPMENT_GUIDE.md) | setup, settings, tests, browser checks |
| [SECURITY.md](SECURITY.md) | risks, API keys, what leaves the computer |
| [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md) | Docker, requirements, what blocks a server |
| [REMAINING_CORRECTNESS_ISSUES.md](REMAINING_CORRECTNESS_ISSUES.md) | known wrong answers and why |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | showing the project in four minutes |

Plans, audits, benchmarks and detailed references from the time of building are in [project-records/](../project-records/README.md).

**Changing the guide:** edit `COMPLETE_GUIDE.md`, then run `codeautopsy/venv/Scripts/python.exe docs/site/build.py` from the project folder. It rebuilds the website from the same text. Do not edit `site/index.html` by hand.
