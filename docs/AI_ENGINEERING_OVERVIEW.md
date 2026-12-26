# AI engineering in CodeAutopsy

For an engineer who wants to know how a question becomes an answer with sources, and what each part does and does not guarantee. Paths are relative to `codeautopsy/`.

```
GitHub ─ ingestion ─ parsing ─ blueprint ─ Overview
                        └─ chunking ─ index ─ retrieval ─ context ─ model ─ checks ─ answer + citations
```

## 1. Ingestion at a fixed commit

- **What:** downloads the files of one commit and records its SHA and each file's git blob hash.
- **Why:** a citation is only checkable if everyone looks at the same version.
- **Code:** `ingestion/github_client.py`, `file_filter.py`, `snapshot.py`
- **Evidence:** `tests/test_product_journey.py`; links are built only for pinned snapshots (`tests/test_qa_citations.py`)
- **Limits:** large and binary files are skipped. If GitHub does not return the commit, the repository is marked unpinned and gets no links.

## 2. Parsing and structural analysis

- **What:** Tree-sitter finds functions, classes, imports and calls; extractors find routes, databases, services and configuration. The result is one validated file, the RepoBlueprint.
- **Why:** facts found by rules can be cited and repeated. A model's impression cannot.
- **Code:** `parsing/`, `parsing/extractors/`, `blueprint/`
- **Evidence:** `tests/test_phase3_blueprint.py`, against repositories with hand-written expected results
- **Limits:** static only; nothing is run. Calls resolved by a heuristic are marked *inferred*.

## 3. Chunking

- **What:** cuts code along functions and classes, and keeps path, symbol and line numbers with each piece.
- **Why:** search should return a unit a person can read, and a citation needs exact lines.
- **Code:** `chunking/smart_chunker.py`, `structure.py`, `metadata_enricher.py`
- **Evidence:** `docs/evaluation/IDENTIFIER_RETRIEVAL.md`
- **Limits:** README files are not indexed. Very long functions are split.

## 4. Embeddings and vector search

- **What:** turns chunks and the question into vectors with `all-MiniLM-L6-v2` and finds near ones in ChromaDB, one collection per repository.
- **Why:** finds code that means the same without sharing words.
- **Code:** `chunking/embedder.py`, `vector_store.py`
- **Evidence:** the "semantic only" row in `docs/evaluation/RETRIEVAL_BENCHMARK.md`
- **Limits:** a small general model, not trained on code.

## 5. Keyword search

- **What:** BM25 with a tokenizer that splits identifiers, so `getUserName` matches "user name".
- **Why:** developers ask with exact names, which vectors blur.
- **Code:** `rag/tokenization.py`, `rag/hybrid_retriever.py`
- **Evidence:** `docs/evaluation/IDENTIFIER_RETRIEVAL.md`
- **Limits:** weak alone when the question shares no word with the code.

## 6. Fusion, and why there is no reranker

- **What:** both result lists are merged by rank (RRF, k = 60). Cross-encoder reranking and MMR exist but are off.
- **Why:** scores of two methods are not comparable; ranks are. The reranker did not meet a bar set before the final run, and added about 0.7 s.
- **Code:** `rag/hybrid_retriever.py`, `rag/reranking.py`
- **Evidence:** `docs/evaluation/RETRIEVAL_BENCHMARK.md`: median 65 ms against 825 ms, held-out Recall@5 0.471 against 0.529
- **Limits:** the new default scored lower on the held-out set. The questions were few, and their labels were not independently reviewed.

## 7. Follow-ups and context

- **What:** a follow-up is first written out as a search of its own: "Which route calls it?" becomes "Which route calls User.follow?". Then new code is searched. The function text is read again from the stored file, with its decorators and registered route, because the index keeps neither. A class or function named in the question is added the same way, a class with its constructor. For Python, a parser also writes down which exceptions each method raises or catches and what a class inherits. If the question names no code, constants outside functions whose names share two words with it are added.
- **Why:** "it" finds nothing, and a model that cannot see a route invents one. A small model also misreads `try` and `except`.
- **Code:** `rag/followup.py` (rules, no model call), `rag/exact_source.py`, `rag/code_facts.py`, `rag/named_values.py`, `context_builder.py`, `context_compressor.py`
- **Evidence:** `tests/test_followup.py`, `tests/test_exact_facts.py`, `tests/test_code_facts.py`
- **History is not evidence:** the subject comes from the reader's own questions. The model gets the earlier questions, never the earlier answers. A name from an answer is at most an extra search word, and only if the index has it.
- **Limits:** English rules. If the subject is unclear, the reader is asked. Search can still miss the right code. "The two" means the last two names that were asked about.

## 8. Generation and the choice of model

- **What:** one set of rules for every question, one line for its kind, and the code, sent to the one configured model. The default is `phi4-mini` in Ollama. Gemini and Groq are optional.
- **Why:** the repository stays on the machine unless the reader decides otherwise. With a cloud model, the API refuses the first question with a notice (HTTP 428) until the reader agrees.
- **Code:** `prompts/prompt_engine.py`, `rag/provider.py`, `model_router.py`, `llm_client.py`
- **Evidence:** `tests/test_local_only_routing.py` and `test_ollama_client.py` (a local question stays local), `test_qa_conversation.py` (failures)
- **Limits:** no other model is tried when the configured one fails. Overload and timeouts of a cloud model are repeated up to three times; a refused key, an unknown model or a used-up daily quota is not. Without a model there is no answer, only the places found, with the reason.

## 9. Citations, support and correctness

Three different things, and only the first is guaranteed:

| Question | Who checks it |
|---|---|
| Does the cited file and line exist at this commit? | code: `api/citations.py`, `tests/test_qa_citations.py` |
| Do the cited lines show what the sentence says? | the guard, partly |
| Is the sentence true of the repository? | only a reader with the source |

- **What:** citations are built from retrieved chunks, never from text the model wrote. The guard then checks two things. Routes, names, numbers and quoted code are looked up literally (`rag/exact_facts.py`). Sentences are scored by a small entailment model, with a threshold of 0.55 (`rag/faithfulness_guard.py`).
- **What it does with the result:** it adds a note and does not change the text. The answer is withheld only when no sentence is supported and it contains too little that is really in the code. If every name and quoted line in the answer is really in the code, it is also kept when it mentions a code name from the question, or says that the code does not show something.
- **Why not delete doubtful sentences:** that was tried. It removed true sentences, and left others with a changed meaning.
- **Evidence:** `tests/test_exact_facts.py`, `test_qa_integrity.py`, `docs/evaluation/QA_RELIABILITY_EVALUATION.md`
- **Status numbers:** 500 counts as known when the code has its named constant, such as `StatusInternalServerError`. "This is not in the code" gets a note that only the code found was searched.
- **Limits:** the guard does not prove that an answer is right. "Not written in the code found" does not mean false. The entailment score alone is weak for code: it missed half of the true statements in the test set and accepted 4 of 14 false ones.

## 10. The Overview, without a model

- **What:** a short briefing selected from the analysis, README and GitHub description. "What does this project do?" is answered from the same text.
- **Why:** these facts are already known. A model would add cost and possible errors.
- **Code:** `architecture/brief.py`, `api/self_description.py`
- **Evidence:** `tests/test_brief.py`: every source exists, declared packages are not called used, nothing is claimed without evidence
- **Limits:** roles such as "Settings" can come from a file name, and are labelled so. A project's own description may be out of date.

## 11. Stopping

- **What:** Stop closes the request. The server notices, cancels the running Ollama call, and skips the remaining steps. The question is not saved.
- **Why:** hiding the answer in the browser would leave the model busy, and the next question would wait.
- **Path:** `AskPage.tsx` → `AbortController` → `ask_question` in `api/routers/qa.py` → `rag/cancellation.py` → `LLMClient._ollama_chat`
- **Evidence:** `tests/test_cancellation.py`, and runs against the real Ollama in `docs/evaluation/QA_RELIABILITY_EVALUATION.md`
- **Limits:** a search or scoring step that has begun runs to its end, which took up to 4.6 s.

## 12. Evaluation and safety

- **What:** retrieval is measured with labelled questions, decision rules are written before the final run, and settings are tuned on development questions only. Repository text is treated as untrusted everywhere.
- **Why:** without a fixed rule it is easy to pick the result one hoped for.
- **Code:** `eval/`, `parsing/extractors/redaction.py`, `api/source_window.py`, `api/repo_paths.py`
- **Evidence:** `docs/evaluation/RETRIEVAL_BENCHMARK.md`, `HELDOUT_EVALUATION.md`, `tests/test_source_window.py`
- **Answers:** 32 questions were read claim by claim against the source: `docs/evaluation/QA_RELIABILITY_EVALUATION.md`. A later set of 29 new questions is in `docs/evaluation/ANSWER_QUALITY_EVALUATION.md`, the final comparison of versions and models in `ANSWER_QUALITY_RESULTS.md`, and the one with Gemini in `GEMINI_MODEL_BENCHMARK.md`.
- **Limits:** all sets are small, and their reviewer was the AI that wrote the changes. Secret masking works by pattern. The app is meant for local use.
