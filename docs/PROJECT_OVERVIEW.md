# CodeAutopsy × Repponator — Project Overview

> Status of this document: describes the code **as of 2026-12-17** (after Phase 4).
> Anything not implemented is labelled *Planned*. The interactive, Hinglish version of this material
> is the **Engineering Academy** (`?view=academy` in the web app; source in `codeautopsy-web/src/academy/`).

## What it does
Given a public GitHub repository URL, CodeAutopsy downloads the repository, analyses it statically
(Tree-sitter AST, no code execution), and produces:

| Output | Implementation | Current quality |
|---|---|---|
| Architecture views | `codeautopsy/architecture/` ([ARCHITECTURE_VIEWS.md](ARCHITECTURE_VIEWS.md)) | Four deterministic views of the blueprint; evidence on every node and arrow; flows are limited by call resolution |
| File graph (older) | `codeautopsy/diagram/mermaid_generator.py` | Shown in the Q&A workspace; file-level, from the raw call graph |
| Repponator story | `codeautopsy/story/context_builder.py` → `repponator.py` | One LLM call; README-anchored; no evidence IDs |
| RAG Q&A | `codeautopsy/rag/` | Hybrid retrieval + faithfulness guard; retrieval quality **not yet measured** |

## Design principle
*The LLM explains the repository; it must not invent it.* This is a **goal**. It is not yet enforced:
see "Known gaps" below and `ENGINEERING_ROADMAP.md`.

## Known gaps (verified)
- Call resolution is partial: Phase 1B raised it from 26.6 % / 24.5 % to 42.0 % / 31.9 % (itsdangerous / this repo) with fewer wrong links; the remainder is mostly library/builtin-type receivers. Import-aware resolution is Python-only. See `ENGINEERING_ROADMAP.md` for the measurements.
- Routes, databases, HTTP, queues and infrastructure are extracted (Phase 2, [EVIDENCE.md](EVIDENCE.md)) and connected with components and calls in one model (Phase 3, [REPO_BLUEPRINT.md](REPO_BLUEPRINT.md)), and drawn (Phase 4), but no story or RAG step uses them yet.
- Story does not cite evidence or separate documented from inferred rationale.
- Evaluation covers RAG retrieval only (5 questions, 1 repo) and has **not been run**.

## Repository layout
```
codeautopsy/            Python backend (FastAPI + pipeline)
  ingestion/ parsing/ blueprint/ architecture/ chunking/ rag/ graph/ agent/ diagram/ story/ api/ eval/ tests/
codeautopsy-web/        React + TypeScript frontend (Vite, Tailwind)
  src/architecture/     Architecture views (layout, canvas, evidence panel)
  src/academy/          Engineering Academy (static, offline documentation site)
docs/                   This folder
```
