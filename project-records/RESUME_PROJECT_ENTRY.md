# Résumé entry

## Short

**CodeAutopsy: questions about a codebase, answered with sources** (Python, FastAPI, React, TypeScript)
- Built a tool that analyses a GitHub repository at a fixed commit and answers questions about it with links to exact lines, using a local language model
- Combined keyword and vector search over code split by syntax tree (Tree-sitter, BM25, ChromaDB)
- Evaluated it on 45 sealed questions about three unseen repositories: 30 answers fully right with a 3.8B local model, 40 with an optional cloud model given the same code

## Longer bullets to choose from

- Kept citations out of the model's control: they are built from retrieved code and checked against the commit, so a source cannot be invented
- Added a check that compares each statement with the code and warns the reader. Measured it in both directions: it caught 5 of the 12 answers with an error, and warned on 3 of 13 without one
- Found by running the container that no source file was parsed on Linux: the timeout used a signal that only works in the main thread. Replaced it with the parser's own timeout and added a test
- Closed DNS rebinding and cross-site requests against an API without login, and fixed a path traversal in repository deletion
- Turned off a reranker after measuring that it did not reach a bar set beforehand and added about 0.7 s
- Kept code private by default: only the configured model is ever asked, and a cloud model needs the reader's consent before the first question. Found by blocking the network that a library sent usage statistics, and turned that off
- Found with the evaluation that the answer check rejected right answers with HTTP status numbers; fixed it without letting a wrong one through in the 90 saved answers
- Wrote about 1,500 automated tests, and browser checks of the whole journey at desktop and phone width

## Ready for these questions

| Question | Honest answer |
|---|---|
| How accurate is it? | With the local model, 30 of 45 answers were fully right, 4 partly, 11 wrong. The set is small, and an AI assistant wrote and graded it, not people |
| Does it stop hallucinations? | No. Sources always exist, and a check warns about many doubtful statements, but some wrong answers carry no warning |
| Why not only the cloud model? | It was right more often (40 of 45), but code leaves the computer. So it is a choice, not the default |
| Is it in production? | No. It runs locally. A public service needs accounts, limits and a review |
| Why a small model? | `phi4-mini` runs on a 4 GB laptop GPU (partly on the processor) and keeps the code local. Its limits show in the evaluation |
| What did you do yourself? | Say which parts you wrote and which an AI assistant wrote, and be ready to explain every line you claim |

Do not add numbers of users, stars or "production" claims: there are none to report.
