"""
eval/retrieval_benchmark.py — retrieval quality and latency on a pinned repository, with graded labels.

    python -m eval.retrieval_benchmark build --dataset D.json --checkout DIR --workdir DIR
    python -m eval.retrieval_benchmark run   --dataset D.json --checkout DIR --workdir DIR --split dev --out R.json

``--checkout`` is a git checkout of the dataset's repository at its pinned commit (verified, never executed).
``--workdir`` is a scratch folder: it becomes CODEAUTOPSY_DATA_ROOT, so no real data, database or vector store
is touched. Offline: cached models only; query expansion and HyDE (LLM calls) are disabled.

Ground truth is a list of source references per question: (file, symbol, anchor text, grade). They are checked
against the source and resolved to whatever chunks the current chunking produced, so they survive re-chunking.
Grades: 2 answers the question, 1 supports it. A reference counts as found once, however many chunks hit it.
"""

import argparse
import ctypes
import hashlib
import json
import math
import os
import random
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from eval.fixtures import independent_heldout

ROOT = Path(__file__).resolve().parent.parent
TOP_N = 10

# name -> (retrieval mode, reranker on, MMR lambda (1.0 = no diversity), extra options)
CONFIGS = {
    "A_semantic":            ("semantic", False, 1.0, {}),
    "B_bm25":                ("bm25", False, 1.0, {}),
    "C_rrf":                 ("hybrid", False, 1.0, {}),
    "D_rrf_rerank":          ("hybrid", True, 1.0, {}),
    "E_rrf_rerank_mmr":      ("hybrid", True, 0.7, {}),
    # variants
    "C_rrf_mmr":             ("hybrid", False, 0.7, {}),
    "E_mmr_0.9":             ("hybrid", True, 0.9, {}),
    "B_bm25_nonzero":        ("bm25", False, 1.0, {"nonzero": True}),
    "C_rrf_nonzero":         ("hybrid", False, 1.0, {"nonzero": True}),
    "D_rrf_rerank_nonzero":  ("hybrid", True, 1.0, {"nonzero": True}),
    "D_full_text":           ("hybrid", True, 1.0, {"max_chars": 100_000}),
    "E_full_text":           ("hybrid", True, 0.7, {"max_chars": 100_000}),
    # the application's path: exact-name entity lookup added
    "P_rrf":                 ("hybrid", False, 1.0, {"entity": True}),
    "P_rrf_mmr":             ("hybrid", False, 0.7, {"entity": True}),
    "P_rrf_rerank":          ("hybrid", True, 1.0, {"entity": True}),
    "P_rrf_rerank_mmr":      ("hybrid", True, 0.7, {"entity": True}),
    # what the application does with no environment overrides
    "default":               ("hybrid", None, None, {"entity": True}),
    # tokenizer comparison: "old" is whitespace splitting, "name_weight" adds the symbol-name/path field
    "B_bm25_old":            ("bm25", False, 1.0, {"tokenizer": "old"}),
    "B_bm25_w0.5":           ("bm25", False, 1.0, {"name_weight": 0.5}),
    "B_bm25_w1":             ("bm25", False, 1.0, {"name_weight": 1.0}),
    "B_bm25_w2":             ("bm25", False, 1.0, {"name_weight": 2.0}),
    "C_rrf_old":             ("hybrid", False, 1.0, {"tokenizer": "old"}),
    "default_old":           ("hybrid", None, None, {"entity": True, "tokenizer": "old"}),
    "default_w1":            ("hybrid", None, None, {"entity": True, "name_weight": 1.0}),
    # "rejoin" keeps "added"/"adding" as "add" (BM25_REJOIN_DOUBLED_STEMS)
    "B_bm25_rejoin":         ("bm25", False, 1.0, {"tokenizer": "rejoin"}),
    "default_rejoin":        ("hybrid", None, None, {"entity": True, "tokenizer": "rejoin"}),
}
METRICS = ("recall@5", "recall@10", "precision@5", "mrr@10", "ndcg@5")


# ── Dataset and ground truth ────────────────────────────────────────────────

def load_dataset(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def git(checkout: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(checkout), *args], check=True, capture_output=True, text=True).stdout.strip()


def verify_checkout(dataset: dict, checkout: Path) -> None:
    repo = dataset["repository"]
    head = git(checkout, "rev-parse", "HEAD")
    if head != repo["commit"]:
        raise SystemExit(f"checkout is at {head}, the dataset is pinned to {repo['commit']}")
    if git(checkout, "status", "--porcelain"):
        raise SystemExit("checkout has local changes")


def source_location(text: str, anchor: str) -> tuple[int, str]:
    """1-based line of the single occurrence of ``anchor`` and the hash of that line, or ValueError."""
    hits = [(n, line) for n, line in enumerate(text.splitlines(), 1) if anchor in line]
    if not hits:
        raise ValueError(f"anchor not in the source: {anchor!r}")
    number, line = hits[0]
    return number, hashlib.sha256(line.strip().encode()).hexdigest()[:16]


EXACT, SUMMARY, METADATA, NONE = "exact_source", "summary_supported", "metadata_only", "no_match"
_SUMMARY_TYPES = ("class_summary", "file_summary")


def holds_line(content: str, ref: dict) -> bool:
    """Whether the whole referenced source line is physically in ``content``."""
    if "line_sha" not in ref:
        return ref["anchor"] in content
    return any(hashlib.sha256(line.strip().encode()).hexdigest()[:16] == ref["line_sha"] for line in content.splitlines())


def classify(chunk: dict, ref: dict) -> str:
    """How well one chunk supports one reference. Only ``exact_source`` is primary evidence.

    exact_source       the referenced line is in the chunk's text and inside its line range
    summary_supported  a class or file summary of the referenced class or file that carries its docstring
    metadata_only      the file and symbol (or a file-level chunk) match, but the text does not support the label
    no_match           anything else
    """
    if chunk["file_path"].replace("\\", "/") != ref["file"]:
        return NONE
    kind, symbol = chunk.get("chunk_type"), ref.get("symbol")
    if symbol:
        same = (chunk.get("parent_function") or chunk.get("qualified_name")) == symbol
    else:
        same = kind in ("file_summary", "import_context", "module_context")
    if "line" in ref:         # the chunk's own range places the text
        inside = chunk.get("start_line", ref["line"]) <= ref["line"] <= chunk.get("end_line", ref["line"])
    else:                     # nothing to place it by, so the symbol or file-level chunk has to match too
        inside = same
    if inside and holds_line(chunk["content"], ref):
        return EXACT
    if not same:
        return NONE
    if kind in _SUMMARY_TYPES and (chunk.get("docstring") or "").strip():
        return SUMMARY
    return METADATA


def evidence(questions: list, chunks: list) -> dict:
    """{question id: [{class: {chunk ids}} per reference]}."""
    by_file: dict[str, list] = {}
    for chunk in chunks:
        by_file.setdefault(chunk["file_path"].replace("\\", "/"), []).append(chunk)
    out = {}
    for q in questions:
        refs = []
        for ref in q.get("refs", []):
            found = {EXACT: set(), SUMMARY: set(), METADATA: set()}
            for chunk in by_file.get(ref["file"], []):
                if (kind := classify(chunk, ref)) != NONE:
                    found[kind].add(chunk["chunk_id"])
            refs.append(found)
        out[q["id"]] = refs
    return out


def resolve(questions: list, chunks: list) -> tuple[dict, list]:
    """{question id: [(grade, {exact_source chunk ids}) per reference]}, plus labels nothing in the index matches.

    A label marked ``not_indexed`` that the index now carries is not an error: the flag records the index the
    label was written against.
    """
    found = evidence(questions, chunks)
    resolved, problems = {}, []
    for q in questions:
        refs = q.get("refs", [])
        resolved[q["id"]] = [(ref["grade"], f[EXACT]) for ref, f in zip(refs, found[q["id"]])]
        for ref, f in zip(refs, found[q["id"]]):
            if not (f[EXACT] or f[SUMMARY] or f[METADATA] or ref.get("not_indexed")):
                problems.append(f"{q['id']}: no chunk: {ref['file']} :: {ref.get('symbol')} :: {ref['anchor']!r}")
    return resolved, problems


# ── Metrics ─────────────────────────────────────────────────────────────────

def keyword_matching_only(retriever, hr, search):
    """BM25 results limited to chunks containing at least one query token (a score of 0 is not that test)."""
    position = {c["chunk_id"]: i for i, c in enumerate(retriever.chunks_data)}

    def filtered(words, count):
        tokens = set(retriever._tokenize(" ".join(words)))
        return [c for c in search(words, count) if tokens & retriever.bm25.doc_freqs[position[c.chunk_id]].keys()]
    return filtered


def score_ranking(ranked: list[str], refs: list) -> dict:
    """Metrics for one answerable question. ``refs`` is [(grade, {chunk ids})]."""
    def found(k):
        return sum(1 for _, ids in refs if ids & set(ranked[:k])) / len(refs)

    relevant = set().union(*(ids for _, ids in refs))
    first = next((i for i, cid in enumerate(ranked[:TOP_N], 1) if cid in relevant), None)
    credited, dcg = set(), 0.0
    for position, cid in enumerate(ranked[:5], 1):
        new = [(grade, i) for i, (grade, ids) in enumerate(refs) if i not in credited and cid in ids]
        if new:
            grade, index = max(new)
            credited.add(index)
            dcg += (2 ** grade - 1) / math.log2(position + 1)
    ideal = sum((2 ** g - 1) / math.log2(i + 1) for i, g in enumerate(sorted((g for g, _ in refs), reverse=True)[:5], 1))
    return {
        "recall@5": found(5),
        "recall@10": found(10),
        "precision@5": sum(1 for cid in ranked[:5] if cid in relevant) / 5,
        "mrr@10": 1 / first if first else 0.0,
        "ndcg@5": dcg / ideal if ideal else 0.0,
    }


def aggregate(rows: list[dict]) -> dict:
    return {m: round(statistics.mean(r[m] for r in rows), 4) for m in METRICS} | {"questions": len(rows)}


def bootstrap(first: dict, second: dict, metric: str, samples: int = 10_000) -> dict:
    """Paired percentile bootstrap of mean(first - second). Exploratory: the sample is small."""
    diffs = [first[q][metric] - second[q][metric] for q in sorted(first)]
    rng = random.Random(0)
    means = sorted(statistics.fmean(rng.choices(diffs, k=len(diffs))) for _ in range(samples))
    return {"difference": round(statistics.fmean(diffs), 4), "ci95": [round(means[int(samples * 0.025)], 4), round(means[int(samples * 0.975)], 4)],
            "better": sum(d > 0 for d in diffs), "worse": sum(d < 0 for d in diffs), "same": sum(d == 0 for d in diffs)}


def percentile(values: list, p: float) -> float:
    ordered = sorted(values)
    return ordered[int(p * (len(ordered) - 1))]


def memory_mb() -> float | None:
    """Current working set of this process (Windows); None elsewhere."""
    if os.name != "nt":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
            (n, ctypes.c_size_t) for n in ("peak_ws", "ws", "a", "b", "c", "d", "pagefile", "peak_pagefile")]

    counters = Counters(cb=ctypes.sizeof(Counters))
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    psapi = ctypes.windll.psapi
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
    psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return round(counters.ws / 2**20, 1)


# ── Index ───────────────────────────────────────────────────────────────────

def repo_folder(dataset: dict) -> Path:
    import config
    return config.DATA_DIR / f"{dataset['repository']['owner']}__{dataset['repository']['name']}"


def source_hash(*folders: str) -> str:
    """A version for code that has no version number: the hash of its source files."""
    digest = hashlib.sha256()
    for folder in folders:
        for path in sorted((ROOT / folder).rglob("*.py")):
            digest.update(path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


def model_revision(name: str) -> str | None:
    ref = Path.home() / ".cache/huggingface/hub" / f"models--{name.replace('/', '--')}" / "refs" / "main"
    return ref.read_text().strip() if ref.exists() else None


def build(dataset: dict, checkout: Path) -> None:
    import config
    from chunking.chunk_orchestrator import chunk_and_embed_repository
    from ingestion.file_filter import get_doc_file_label, get_file_language, should_fetch_file
    from ingestion.snapshot import git_blob_sha
    from parsing.parse_orchestrator import parse_repository

    meta = dataset["repository"]
    source = checkout / meta["root"]
    repo = repo_folder(dataset)
    shutil.rmtree(repo, ignore_errors=True)
    entries = []
    for path in sorted(source.rglob("*")):
        rel = path.relative_to(source).as_posix()
        if not path.is_file() or "__pycache__" in rel:
            continue
        data = path.read_bytes()
        if not data or not should_fetch_file(rel, len(data))[0]:
            continue
        target = repo / "files" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        entries.append({"path": rel, "language": get_file_language(rel) or get_doc_file_label(rel) or "Unknown",
                        "size_bytes": len(data), "sha": git_blob_sha(data)})
    manifest = {"repo": {"owner": meta["owner"], "name": meta["name"]}, "files": entries, "skipped_files": [],
                "fetch_timestamp": "2026-01-01T00:00:00Z"}
    (repo / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    started = time.perf_counter()
    parse_repository(repo, force_reparse=True)
    parsed = time.perf_counter()
    chunk_and_embed_repository(repo, force_rechunk=True)
    chunks = (repo / "chunks" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()
    snapshot = {
        **meta,
        "tree": git(checkout, "rev-parse", "HEAD^{tree}"),
        "root_tree": git(checkout, "rev-parse", "HEAD^{tree}" if meta["root"] == "." else f"HEAD:{meta['root']}"),
        "files_indexed": len(entries),
        "chunks": len(chunks),
        "parser_version": source_hash("parsing"),
        "chunker_version": source_hash("chunking"),
        "chunk_config": {k: getattr(config, k) for k in ("MAX_CHUNK_TOKENS", "CHUNK_OVERLAP_TOKENS", "MIN_CHUNK_TOKENS")},
        "embedding_model": config.EMBEDDING_MODEL_NAME,
        "embedding_revision": model_revision(f"sentence-transformers/{config.EMBEDDING_MODEL_NAME}"),
        "parse_seconds": round(parsed - started, 1),
        "chunk_embed_seconds": round(time.perf_counter() - parsed, 1),
    }
    (repo / "snapshot.json").write_text(json.dumps(snapshot, indent=1), encoding="utf-8")
    print(json.dumps(snapshot, indent=1))


# ── Run ─────────────────────────────────────────────────────────────────────

class NoLLM:
    def generate_short(self, *args, **kwargs):
        from rag.llm_client import LLMError
        raise LLMError("no LLM in this evaluation")


def split_questions(dataset: dict, split: str) -> list[dict]:
    """``heldout`` leaves out fixtures: questions of that split that were used in development."""
    if split == "heldout":
        return independent_heldout(dataset)
    return [q for q in dataset["questions"] if split == "all" or q["split"] == split]


def run(dataset: dict, split: str, names: list[str], repeats: int) -> dict:
    import logging

    import config
    from chunking.embedder import Embedder
    from chunking.vector_store import VectorStore
    from rag import hybrid_retriever as hr
    from rag.context_builder import ContextBuilder
    from rag.query_processor import QueryProcessor
    from rag.response_formatter import ResponseFormatter

    logging.disable(logging.WARNING)
    repo = repo_folder(dataset)
    chunk_rows = [json.loads(line) for line in (repo / "chunks" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    by_id = {c["chunk_id"]: c for c in chunk_rows}
    for q in dataset["questions"]:
        for ref in q.get("refs", []):
            line, digest = source_location((repo / "files" / ref["file"]).read_text(encoding="utf-8"), ref["anchor"])
            if (line, digest) != (ref["line"], ref["line_sha"]):
                raise SystemExit(f"{q['id']}: the source no longer matches the label for {ref['file']}:{ref['line']}")
    questions = split_questions(dataset, split)
    truth, problems = resolve(questions, chunk_rows)
    if problems:
        raise SystemExit("labels that no chunk carries:\n" + "\n".join(problems))
    found = evidence(questions, chunk_rows)
    supported = {q["id"]: [(ref["grade"], f[SUMMARY]) for ref, f in zip(q.get("refs", []), found[q["id"]])] for q in questions}
    either = {i: [(g, a | b) for (g, a), (_, b) in zip(truth[i], supported[i])] for i in truth}

    memory = {"before_models": memory_mb()}
    started = time.perf_counter()
    retriever = hr.HybridRetriever(VectorStore(), Embedder(), dataset["repository"]["owner"],
                                   dataset["repository"]["name"], preload_cross_encoder=False)
    retriever.embedder.embed_query("warm up")
    index_seconds = time.perf_counter() - started
    memory["index_and_embedder"] = memory_mb()
    started = time.perf_counter()
    model = hr._load_cross_encoder()
    if model is None:
        raise SystemExit("the cross-encoder is not cached: retrieval quality NOT verified")
    load_seconds = time.perf_counter() - started
    started = time.perf_counter()
    model.predict([("warm up", "warm up " * 100)] * 25, show_progress_bar=False)
    cold = {"index_and_embedder_s": round(index_seconds, 2), "reranker_load_s": round(load_seconds, 2),
            "first_inference_s": round(time.perf_counter() - started, 2)}
    memory["with_reranker"] = memory_mb()

    # Both BM25 indexes over the same chunks, with their build cost.
    from rank_bm25 import BM25Okapi

    from rag.tokenization import tokenize, tokenize_rejoined, whitespace_tokenize
    indexes, bm25_cost = {}, {}
    started = time.perf_counter()
    new = BM25Okapi([tokenize(c.get("content", "")) for c in retriever.chunks_data])
    bm25_cost["new"] = {"build_s": round(time.perf_counter() - started, 2)}
    names_field = BM25Okapi([tokenize(f"{c.get('qualified_name', '')} {c.get('file_path', '')}") or [""] for c in retriever.chunks_data])
    indexes["new"] = (tokenize, new, names_field)          # the name field is scored only when a config weights it
    started = time.perf_counter()
    old = BM25Okapi([whitespace_tokenize(c.get("content", "")) for c in retriever.chunks_data])
    bm25_cost["old"] = {"build_s": round(time.perf_counter() - started, 2)}
    indexes["old"] = (whitespace_tokenize, old, None)
    started = time.perf_counter()
    rejoined = BM25Okapi([tokenize_rejoined(c.get("content", "")) for c in retriever.chunks_data])
    bm25_cost["rejoin"] = {"build_s": round(time.perf_counter() - started, 2)}
    indexes["rejoin"] = (tokenize_rejoined, rejoined, None)
    for name, (_, content, name_field) in indexes.items():
        fields = [f for f in (content, name_field) if f is not None]
        bm25_cost[name] |= {"vocabulary": sum(len(f.idf) for f in fields), "postings": sum(len(d) for f in fields for d in f.doc_freqs)}

    def use(tokenizer: str, weight: float | None = None):
        retriever._tokenize, retriever.bm25, retriever.bm25_names = indexes[tokenizer]
        hr.BM25_NAME_WEIGHT = config.BM25_NAME_WEIGHT if weight is None else weight

    processor = QueryProcessor(NoLLM())
    processed = {q["id"]: processor.process(q["question"]) for q in questions}

    # Stage timers: each wraps the real method, so what is measured is what runs.
    stages: dict[str, float] = {}

    def timed(stage, function):
        def wrapper(*args, **kwargs):
            t = time.perf_counter()
            try:
                return function(*args, **kwargs)
            finally:
                stages[stage] = stages.get(stage, 0.0) + (time.perf_counter() - t) * 1000
        return wrapper

    retriever.embedder.embed_query = timed("query_embedding", retriever.embedder.embed_query)
    retriever.vector_store.query = timed("semantic_search", retriever.vector_store.query)
    keyword_search = timed("bm25", retriever._keyword_search_stemmed)
    entity_lookup = timed("entity_lookup", retriever._entity_lookup)
    retriever._cross_encode = timed("reranker", retriever._cross_encode)
    retriever._mmr_select = timed("mmr", retriever._mmr_select)

    matching_search = keyword_matching_only(retriever, hr, keyword_search)

    def retrieve(name: str, query, n: int = TOP_N):
        mode, rerank, lam, options = CONFIGS[name]
        use(options.get("tokenizer", "new"), options.get("name_weight"))
        if mode == "semantic":
            return retriever._semantic_search(query.cleaned, config.TOP_K_SEMANTIC, "semantic")[:n]
        keywords = matching_search if options.get("nonzero") else keyword_search

        if mode == "bm25":
            return keywords(query.keywords, config.TOP_K_KEYWORD)[:n]
        retriever._keyword_search_stemmed = keywords
        retriever._entity_lookup = entity_lookup if options.get("entity") else (lambda entities: [])
        rerank = config.RERANK_ENABLED if rerank is None else rerank
        lam = config.MMR_LAMBDA if lam is None else lam
        retriever._mmr_lambda = lam
        hr.RERANK_MAX_CHARS = options.get("max_chars", config.RERANK_MAX_CHARS)
        hr._load_cross_encoder = lambda: model if rerank else None
        hr._cross_encoder_available = rerank
        hr.RERANK_ENABLED = rerank
        results = retriever.retrieve(query, n_results=n)
        if rerank and results and results[0].ranking_method != "cross_encoder":
            raise SystemExit(f"{name}: reranking did not run")
        return results

    def describe(chunk, refs):
        row = by_id[chunk.chunk_id]
        return {"chunk_id": chunk.chunk_id, "file": row["file_path"], "symbol": row.get("qualified_name"),
                "type": row.get("chunk_type"), "fusion_rank": chunk.fusion_rank or None,
                "rerank_score": None if chunk.rerank_score is None else round(chunk.rerank_score, 3),
                "semantic_score": round(chunk.semantic_score, 4), "keyword_score": round(chunk.keyword_score, 4),
                "source_ranks": chunk.source_ranks, "matches": [i for i, (_, ids) in enumerate(refs) if chunk.chunk_id in ids],
                "evidence": [classify(row, ref) for ref in by_question.get(current, [])]}

    by_question, current = {q["id"]: q.get("refs", []) for q in questions}, None
    answerable = [q for q in questions if q.get("refs")]
    configs = {}
    for name in names:
        per_question, latencies, breakdown, unstable = {}, [], [], []
        retrieve(name, processed[questions[0]["id"]])      # warm up
        for q in questions:
            runs = []
            for _ in range(repeats):
                stages.clear()
                t = time.perf_counter()
                results = retrieve(name, processed[q["id"]])
                total = (time.perf_counter() - t) * 1000
                latencies.append(total)
                breakdown.append(dict(stages) | {"total": total})
                runs.append([c.chunk_id for c in results])
            if any(r != runs[0] for r in runs):
                unstable.append(q["id"])
            refs = truth[q["id"]]
            current = q["id"]
            entry = {"top": [describe(c, refs) for c in results]}
            if refs:
                entry |= score_ranking(runs[0], refs)                                  # primary: exact source only
                entry["summary_supported"] = score_ranking(runs[0], supported[q["id"]])
                entry["exact_or_summary"] = score_ranking(runs[0], either[q["id"]])
            per_question[q["id"]] = entry
        stage_names = sorted({k for b in breakdown for k in b} - {"total", "semantic_search", "query_embedding"})
        parts = {k: [b.get(k, 0.0) for b in breakdown] for k in ["query_embedding", "semantic_search", *stage_names]}
        parts["rrf_and_other"] = [max(0.0, b["total"] - sum(v for k, v in b.items() if k != "total")) for b in breakdown]
        configs[name] = {
            "settings": {"mode": CONFIGS[name][0], "reranker": CONFIGS[name][1], "mmr_lambda": CONFIGS[name][2], **CONFIGS[name][3]},
            "aggregate": aggregate([per_question[q["id"]] for q in answerable]),
            **{f"aggregate_{kind}": aggregate([per_question[q["id"]][kind] for q in answerable])
               for kind in ("summary_supported", "exact_or_summary")},
            "by_category": {cat: aggregate([per_question[q["id"]] for q in answerable if q["category"] == cat])
                            for cat in sorted({q["category"] for q in answerable})},
            "latency_ms": {"median": round(statistics.median(latencies), 1), "p95": round(percentile(latencies, 0.95), 1),
                           "stages_median": {k: round(statistics.median(v), 2) for k, v in parts.items()},
                           "stages_p95": {k: round(percentile(v, 0.95), 2) for k, v in parts.items()}},
            "unstable_questions": unstable,
            "per_question": per_question,
        }
        print(f"  done {name}", flush=True)

    # The whole candidate pool once, so a miss can be traced to retrieval, reranking or selection.
    pools = {}
    for q in questions:
        refs = truth[q["id"]]
        pool = retrieve("D_rrf_rerank", processed[q["id"]], n=100)
        words = processed[q["id"]].keywords
        hits = keyword_search(words, config.TOP_K_KEYWORD)
        pools[q["id"]] = {"size": len(pool), "query_type": processed[q["id"]].query_type.value,
                          "bm25_hits": len(hits), "bm25_non_matching": len(hits) - len(matching_search(words, config.TOP_K_KEYWORD)),
                          "bm25_zero_score": sum(1 for c in hits if c.keyword_score == 0),
                          "keywords": processed[q["id"]].keywords,
                          "relevant": [{"ref": i, "grade": g,
                                        "in_pool": [{"fusion_rank": c.fusion_rank, "reranked_position": pos, "rerank_score": round(c.rerank_score, 3),
                                                     "beyond_512": ref_beyond(q["refs"][i], c.content)}
                                                    for pos, c in enumerate(pool, 1) if c.chunk_id in ids]}
                                       for i, (g, ids) in enumerate(refs)],
                          "top_rerank_score": round(max(c.rerank_score for c in pool), 3) if pool else None}

    analysis = {}
    for q in questions:
        query, refs = processed[q["id"]], truth[q["id"]]
        semantic = [c.chunk_id for c in retriever._semantic_search(query.cleaned, config.TOP_K_SEMANTIC, "semantic")]
        named = entity_lookup(query.extracted_entities)    # the real one: configs stub the attribute
        lists = {"semantic": semantic, "name_lookup": [c.chunk_id for c in named]}
        for version in ("old", "new"):
            use(version)
            lists[f"bm25_{version}"] = [c.chunk_id for c in retriever._keyword_search_stemmed(query.keywords, config.TOP_K_KEYWORD)]
            lists[f"union_{version}"] = semantic + lists[f"bm25_{version}"] + lists["name_lookup"]
        relevant = set().union(*(ids for _, ids in refs)) if refs else set()
        final = {n: [c["chunk_id"] for c in configs[n]["per_question"][q["id"]]["top"]] for n in configs}
        analysis[q["id"]] = {
            "coverage": {n: [bool(ids & set(v)) for _, ids in refs] for n, v in lists.items()},
            "results": {n: len(v) for n, v in lists.items()},
            "irrelevant_in_top5": {n: sum(c not in relevant for c in v[:5]) for n, v in final.items()},
            "entities": query.extracted_entities,
            "name_lookup": [{"symbol": by_id[c.chunk_id].get("qualified_name"), "relevant": c.chunk_id in relevant} for c in named],
            "failures": {n: [failure(ids, lists["union_old" if "tokenizer" in CONFIGS[n][3] else "union_new"], v, CONFIGS[n])
                             for _, ids in refs] for n, v in final.items()},
        }
    use("new")

    # Context assembly and response formatting, on the application's default retrieval.
    builder, formatter, formatting = ContextBuilder(), ResponseFormatter(), []
    for q in questions:
        results = retrieve("P_rrf_rerank_mmr", processed[q["id"]])
        t = time.perf_counter()
        context = builder.build(processed[q["id"]], results, [], None)
        formatter.format(q["question"], "An answer naming " + str(results[0].metadata.get("qualified_name")),
                         context, processed[q["id"]], "bench", 1, "none", 0.0)
        formatting.append((time.perf_counter() - t) * 1000)

    scores = {name: {qid: r for qid, r in c["per_question"].items() if "recall@5" in r} for name, c in configs.items()}
    pairs = [("C_rrf", "A_semantic"), ("C_rrf", "B_bm25"), ("D_rrf_rerank", "C_rrf"), ("E_rrf_rerank_mmr", "D_rrf_rerank"),
             ("E_rrf_rerank_mmr", "C_rrf"), ("P_rrf_rerank", "P_rrf"), ("C_rrf_nonzero", "C_rrf"), ("D_full_text", "D_rrf_rerank"),
             ("B_bm25", "B_bm25_old"), ("C_rrf", "C_rrf_old"), ("default", "default_old"), ("default", "C_rrf"), ("default", "A_semantic"),
             ("B_bm25_w1", "B_bm25"), ("default_w1", "default"),
             ("B_bm25_rejoin", "B_bm25"), ("default_rejoin", "default")]
    return {
        "evaluated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset_version": dataset["version"], "split": split, "repeats": repeats, "top_n": TOP_N,
        "snapshot": json.loads((repo / "snapshot.json").read_text(encoding="utf-8")),
        "reranker_model": "cross-encoder/ms-marco-MiniLM-L-6-v2",
        "reranker_revision": model_revision("cross-encoder/ms-marco-MiniLM-L-6-v2"),
        "candidate_pool": {"semantic": config.TOP_K_SEMANTIC, "keyword": config.TOP_K_KEYWORD, "rerank_pool_cap": hr._RERANK_POOL,
                           "rrf_k": hr._RRF_K, "hyde": False, "query_expansion": False},
        "retrieval_code_version": source_hash("rag"),
        "cold_start": cold, "memory_mb": memory,
        "formatting_ms_median": round(statistics.median(formatting), 2),
        "bm25_index_cost": bm25_cost,
        "analysis": analysis,
        "bootstrap": {f"{a} - {b}": {m: bootstrap(scores[a], scores[b], m) for m in ("recall@5", "mrr@10", "ndcg@5")}
                      for a, b in pairs if a in scores and b in scores},
        "questions": [{k: q[k] for k in ("id", "split", "category", "question")} | {"refs": q.get("refs", [])} for q in questions],
        "pools": pools, "configs": configs,
    }


def failure(ids: set, candidates: list, final: list, settings: tuple) -> str:
    """Why a referenced piece of evidence is, or is not, in the top 5 of one configuration."""
    if ids & set(final[:5]):
        return "found"
    mode, rerank = settings[0], settings[1]
    if mode == "hybrid" and not ids & set(candidates):
        return "candidate_generation"
    if mode != "hybrid" and not ids & set(final):
        return "not_in_top10"
    return "reranking" if rerank else "ranking"


def ref_beyond(ref: dict, content: str) -> bool | None:
    """Whether the anchor starts after the reranker's default 512-character window (None: not in the content)."""
    at = content.find(ref["anchor"])
    return None if at < 0 else at >= 512


def summary(report: dict) -> str:
    lines = [f"# Retrieval benchmark: {report['snapshot']['name']} @ {report['snapshot']['commit'][:12]}, split {report['split']}",
             "", f"Dataset {report['dataset_version']}, {report['snapshot']['chunks']} chunks, evaluated {report['evaluated_at']}.", "",
             "| Configuration | " + " | ".join(METRICS) + " | median ms | p95 ms |", "|" + "---|" * (len(METRICS) + 3)]
    for name, c in report["configs"].items():
        lines.append(f"| {name} | " + " | ".join(f"{c['aggregate'][m]:.3f}" for m in METRICS)
                     + f" | {c['latency_ms']['median']} | {c['latency_ms']['p95']} |")
    lines += ["", "## Summary-supported evidence (reported separately, never part of the figures above)", "",
              "| Configuration | summary recall@5 | summary mrr@10 | exact-or-summary recall@5 | exact-or-summary mrr@10 |", "|---|---|---|---|---|"]
    for name, c in report["configs"].items():
        lines.append(f"| {name} | " + " | ".join(f"{c[f'aggregate_{kind}'][m]:.3f}" for kind in ("summary_supported", "exact_or_summary")
                                                 for m in ("recall@5", "mrr@10")) + " |")
    main = [n for n in ("A_semantic", "B_bm25_old", "B_bm25", "C_rrf_old", "C_rrf", "default", "P_rrf_rerank", "D_rrf_rerank") if n in report["configs"]]
    for metric in ("recall@5", "mrr@10"):
        lines += ["", f"## {metric} by category", "", "| Category | " + " | ".join(main) + " |", "|" + "---|" * (len(main) + 1)]
        for cat in report["configs"][main[0]]["by_category"]:
            lines.append(f"| {cat} | " + " | ".join(f"{report['configs'][n]['by_category'][cat][metric]:.2f}" for n in main) + " |")
    lines += ["", "## Paired differences (bootstrap 95% interval, exploratory)", "", "| Pair | metric | difference | interval | better/worse/same |", "|---|---|---|---|---|"]
    for pair, metrics in report["bootstrap"].items():
        for metric, b in metrics.items():
            lines.append(f"| {pair} | {metric} | {b['difference']:+.3f} | [{b['ci95'][0]:+.3f}, {b['ci95'][1]:+.3f}] | {b['better']}/{b['worse']}/{b['same']} |")
    analysis = [a for a in report["analysis"].values() if a["coverage"]["semantic"]]
    total = sum(len(a["coverage"]["semantic"]) for a in analysis)
    lines += ["", "## Candidate coverage (referenced evidence present anywhere in the candidates)", "", "| Source | refs covered | of |", "|---|---|---|"]
    for source in analysis[0]["coverage"] if analysis else []:
        lines.append(f"| {source} | {sum(sum(a['coverage'][source]) for a in analysis)} | {total} |")
    lines += ["", "## Why referenced evidence misses the top 5", "", "| Configuration | found | candidate_generation | ranking | reranking | not_in_top10 |", "|---|---|---|---|---|---|"]
    for name in main:
        kinds = [k for a in analysis for k in a["failures"][name]]
        lines.append(f"| {name} | " + " | ".join(str(kinds.count(k)) for k in ("found", "candidate_generation", "ranking", "reranking", "not_in_top10")) + " |")
    return "\n".join(lines) + "\n"


def isolate(workdir: Path) -> None:
    """Make ``workdir`` the data folder. Must happen before config is imported."""
    workdir = workdir.resolve()
    if workdir == ROOT or ROOT in workdir.parents:
        raise SystemExit("--workdir must be outside the project")
    if "config" in sys.modules:
        raise SystemExit("config was imported before the data folder could be isolated")
    os.environ["CODEAUTOPSY_DATA_ROOT"] = str(workdir)         # before config is imported anywhere
    os.environ["HF_HUB_OFFLINE"] = "1"
    sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("command", choices=["build", "run"])
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--checkout", required=True, type=Path)
    parser.add_argument("--workdir", required=True, type=Path)
    parser.add_argument("--split", default="dev", choices=["dev", "heldout", "all"])
    parser.add_argument("--configs", nargs="*", default=list(CONFIGS))
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    isolate(args.workdir)

    dataset = load_dataset(args.dataset)
    verify_checkout(dataset, args.checkout)
    if args.command == "build":
        build(dataset, args.checkout)
        return
    if args.split != "dev" and "review" in dataset:
        raise SystemExit("this dataset's held-out questions run only through: python -m eval.heldout")
    if args.out and args.out.exists():
        raise SystemExit(f"{args.out} exists; results are never overwritten")
    report = run(dataset, args.split, args.configs, args.repeats)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=1, default=lambda o: o.item()), encoding="utf-8")   # NumPy scalars
        args.out.with_suffix(".md").write_text(summary(report), encoding="utf-8")
    print(summary(report))


if __name__ == "__main__":
    main()
