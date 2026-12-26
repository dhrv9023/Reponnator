"""
eval/rerank_eval.py — retrieval quality, stability and latency of reranking, with the real cross-encoder.

    python -m eval.rerank_eval [--baseline OLD_hybrid_retriever.py] [--repeats 3] [--out FILE.json]

Everything is built in a temporary data folder from the itsdangerous snapshot in tests/fixtures, so every
variant sees the same chunks and questions (eval/golden.jsonl). Offline: the models must already be cached,
and the query-expansion / HyDE LLM calls are made to fail, so neither runs. Relevance labels are binary, and
the set is one small library: treat differences of a question or two as noise.

``--baseline`` adds the pre-repair retriever for comparison, e.g.
    git show HEAD:codeautopsy/rag/hybrid_retriever.py > old_hybrid.py
"""

import argparse
import importlib.util
import json
import logging
import os
import re
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

_TMP = tempfile.mkdtemp(prefix="codeautopsy-rerank-eval-")
os.environ["CODEAUTOPSY_DATA_ROOT"] = _TMP                      # before config is imported anywhere
os.environ["HF_HUB_OFFLINE"] = "1"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config                                                   # noqa: E402
from chunking.chunk_orchestrator import chunk_and_embed_repository   # noqa: E402
from chunking.embedder import Embedder                          # noqa: E402
from chunking.vector_store import VectorStore                   # noqa: E402
from eval.rag_evaluator import RAGEvaluator, resolve_golden_chunk_ids   # noqa: E402
from parsing.parse_orchestrator import parse_repository         # noqa: E402
from rag import hybrid_retriever                                # noqa: E402
from rag.llm_client import LLMError                             # noqa: E402
from rag.query_processor import QueryProcessor                  # noqa: E402
from tests.itsdangerous_fixture import make_itsdangerous        # noqa: E402

TOP_N = 10


class NoLLM:
    def generate_short(self, *args, **kwargs):
        raise LLMError("no LLM in this evaluation")


def probe_questions(chunk_rows: list, processor) -> list:
    """
    Known-item queries built mechanically: the first docstring sentence of each documented function or method,
    whose chunk is the single target. Many more queries than the golden set and nobody picks them, but they
    share words with their targets, so read the numbers as a comparison of variants, not as user-facing quality.
    """
    found: dict[str, set] = {}
    for row in chunk_rows:
        if row.get("chunk_type") not in ("function", "method", "FUNCTION", "METHOD"):
            continue
        doc = re.search(r'("""|\'\'\')(.+?)\1', row.get("content", ""), re.S)
        if not doc:
            continue
        sentence = re.split(r"(?<=\.)\s|\n\s*\n", doc.group(2).strip())[0]
        sentence = " ".join(sentence.split())
        if len(sentence.split()) >= 4:
            found.setdefault(sentence, set()).add(row["chunk_id"])
    return [(f"p{i:03}", processor.process(text), ids) for i, (text, ids) in enumerate(sorted(found.items()), 1)]


def load_baseline(path: str):
    spec = importlib.util.spec_from_file_location("baseline_hybrid_retriever", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measure(module, mmr_lambda: float, reranker_on: bool, model, questions: list, repeats: int) -> dict:
    module._load_cross_encoder = lambda: model if reranker_on else None
    module._cross_encoder_available = reranker_on
    module.RERANK_ENABLED = reranker_on
    retriever = module.HybridRetriever(VectorStore(), Embedder(), "pallets", "itsdangerous",
                                       mmr_lambda=mmr_lambda, preload_cross_encoder=False)
    retriever.retrieve(questions[0][1], n_results=TOP_N)        # warm up, not timed
    metrics = {m: [] for m in ("recall@5", "recall@10", "mrr@10", "ndcg@5", "precision@5")}
    latencies, unstable, per_question, methods = [], [], {}, set()
    for qid, processed, golden in questions:
        runs = []
        for _ in range(repeats):
            started = time.perf_counter()
            results = retriever.retrieve(processed, n_results=TOP_N)
            latencies.append((time.perf_counter() - started) * 1000)
            runs.append([c.chunk_id for c in results])
            if results[0].rerank_score is not None:
                methods.add("cross_encoder")
        ids = runs[0]
        if module is hybrid_retriever and reranker_on and "cross_encoder" not in methods:
            raise SystemExit("reranking did not run: the result would be mislabelled")
        if any(run != ids for run in runs):
            unstable.append(qid)
        row = {
            "recall@5": RAGEvaluator._recall_at_k(ids, golden, 5),
            "recall@10": RAGEvaluator._recall_at_k(ids, golden, 10),
            "mrr@10": RAGEvaluator._mrr_at_k(ids, golden, 10),
            "ndcg@5": RAGEvaluator._ndcg_at_k(ids, golden, 5),
            "precision@5": len(set(ids[:5]) & golden) / 5,
        }
        per_question[qid] = row
        for name, value in row.items():
            metrics[name].append(value)
    return {
        **{name: round(statistics.mean(values), 4) for name, values in metrics.items()},
        "unstable_questions": unstable,
        "latency_ms_median": round(statistics.median(latencies), 1),
        "latency_ms_p95": round(sorted(latencies)[int(0.95 * (len(latencies) - 1))], 1),
        "per_question": per_question,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    parser.add_argument("--baseline", help="pre-repair rag/hybrid_retriever.py to compare against")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--out", help="write the full result as JSON")
    parser.add_argument("--probe", action="store_true", help="use the docstring known-item queries instead of golden.jsonl")
    args = parser.parse_args()
    logging.disable(logging.WARNING)

    repo = make_itsdangerous(config.DATA_DIR)
    parse_repository(repo, force_reparse=True)
    chunk_and_embed_repository(repo, force_rechunk=True)
    chunk_rows = [json.loads(line) for line in (repo / "chunks" / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]

    processor = QueryProcessor(NoLLM())
    questions = []
    for line in (ROOT / "eval" / "golden.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        item = json.loads(line)
        ids, problems = resolve_golden_chunk_ids(item, chunk_rows)
        if problems or not ids:
            raise SystemExit(f"golden set does not match the chunks: {item['id']}: {problems}")
        questions.append((item["id"], processor.process(item["question"]), set(ids)))

    if args.probe:
        questions = probe_questions(chunk_rows, processor)

    model = hybrid_retriever._load_cross_encoder()
    if model is None:
        raise SystemExit("the cross-encoder is not available offline: retrieval quality NOT verified")

    lam = 0.7
    variants = {"corrected, reranker on": (hybrid_retriever, lam, True),
                "corrected, reranker off": (hybrid_retriever, lam, False),
                "corrected, reranker on, no MMR": (hybrid_retriever, 1.0, True),
                "shipped default (off, no MMR)": (hybrid_retriever, 1.0, False)}
    if args.baseline:
        baseline = load_baseline(args.baseline)
        variants["before repair, reranker on"] = (baseline, lam, True)
        variants["before repair, reranker off"] = (baseline, lam, False)

    # How often the old division would have inverted the order: no candidate in the pool scores above zero.
    retriever = hybrid_retriever.HybridRetriever(VectorStore(), Embedder(), "pallets", "itsdangerous", preload_cross_encoder=False)
    hybrid_retriever._cross_encoder_available = hybrid_retriever.RERANK_ENABLED = True
    inverted = [qid for qid, processed, _ in questions
                if max(c.rerank_score for c in retriever.retrieve(processed, n_results=100)) <= 0]

    report = {"repository": "pallets/itsdangerous (tests/fixtures snapshot)", "chunks": len(chunk_rows),
              "questions": len(questions), "question_set": "docstring probe" if args.probe else "eval/golden.jsonl", "top_n": TOP_N, "repeats": args.repeats,
              "model": "cross-encoder/ms-marco-MiniLM-L-6-v2", "questions_with_no_positive_score": inverted,
              "variants": {name: measure(*spec, model, questions, args.repeats) for name, spec in variants.items()}}
    print(f"{report['questions']} questions, {report['chunks']} chunks, all-non-positive pools: {inverted}")
    columns = ("recall@5", "recall@10", "mrr@10", "ndcg@5", "precision@5", "latency_ms_median", "latency_ms_p95")
    print(f"{'variant':34}" + "".join(f"{c.replace('latency_ms_', 'ms_'):>13}" for c in columns) + "  unstable")
    for name, result in report["variants"].items():
        print(f"{name:34}" + "".join(f"{result[c]:>13}" for c in columns) + f"  {len(result['unstable_questions'])}")
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
