# Final release report

Date: 2026-12-25. Base: commit `6facc89` with uncommitted work. This closes the engineering work; no further phase is planned.

## Verdict

| Mode | Verdict | Deciding reason |
|---|---|---|
| Local portfolio demo | **Ready with limitations** | The whole journey works, also from a clean install. Answers can be wrong |
| Private demo on a server | **Blocked** | No login and no HTTPS. See the steps in [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md) |
| Public service for several users | **Blocked** | No accounts, separation of users, limits or independent review |

## Checks

| Check | Result |
|---|---|
| Backend tests, Windows | 1,311 passed, 0 failed, 0 skipped |
| Backend tests, Linux container | 1,306 passed, 1 failed: it needs the optional reranker model, which was not in that container. This run was before the last two fixes (GitHub quota, simultaneous jobs) |
| TypeScript, production build | clean |
| ESLint | 11 problems, the same number as before this milestone |
| Journey in a browser, from an empty data folder | 74 of 74 |
| Report pages in a browser, stand-in model | 51 of 51 |
| Security requests against the running server | all refused as intended |
| Dependencies | npm: 0 advisories in what ships, 19 in development tools. Python: advisories for 20 of 153 packages, none in a feature this application uses as far as a code search shows |

## Manual checklist

| # | Item | Result |
|---|---|---|
| 1 | Clean install from the documented steps | pass, done before the final fixes; none of them changed a dependency |
| 2 | Submit a repository, see the stages | pass |
| 3 | Overview with commit and origin | pass |
| 4 | Important files open at the right place | pass |
| 5 | Question answered with sources | pass |
| 6 | A source opens and marks its lines | pass |
| 7 | Follow-up understood | pass; 3 of 5 right in the evaluation |
| 8 | Unanswerable question refused | pass, 4 of 4 |
| 9 | Repositories do not mix | pass |
| 10 | Reload keeps the conversation | pass |
| 11 | Stop ends the model's work | pass |
| 12 | Model off, missing or slow is explained | pass |
| 13 | Local questions stay local | pass |
| 14 | Desktop, phone width, both themes | pass |
| 15 | Keyboard focus, no console errors | pass for focus and names; no screen reader test |
| 16 | Home page unchanged | pass: its files are identical to the start of the milestone |

## Known limitations

**Blockers, for a server only:** no login, no HTTPS, no limits per user.

**Accepted for local use:**
- 12 of 25 answers had at least one wrong or unsupported detail, and 7 of those carried no caution.
- Functions with the same name in different files can be mixed up.
- Large repositories take minutes; 619 files took 7 min 18 s.
- Overviews of libraries outside Python are thinner.
- Python packages are pinned to old versions.
- `README.md` has outdated setup steps. A replacement is drafted.
- No licence has been chosen, and there are no screenshots yet.

## Evidence

[Audit](RELEASE_READINESS_AUDIT.md) · [Answer quality](ANSWER_QUALITY_EVALUATION.md) · [Performance and reliability](PERFORMANCE_AND_RELIABILITY.md) · [Deployment](DEPLOYMENT_READINESS.md) · [Security](SECURITY.md) · [Demo script](DEMO_SCRIPT.md) · [README draft](PORTFOLIO_README_DRAFT.md) · [Résumé entry](RESUME_PROJECT_ENTRY.md)
