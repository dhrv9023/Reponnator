"""
eval/rag_evaluator.py — Production RAG Evaluation Pipeline

Implements offline evaluation for all RAG components:

Retrieval metrics
-----------------
  Recall@K    — fraction of golden chunk IDs present in top-K retrieved
  MRR@K       — mean reciprocal rank of first golden chunk in top-K
  NDCG@K      — normalised discounted cumulative gain

Generation metrics
------------------
  BERTScore   — semantic similarity between generated and reference answer
  Faithfulness — NLI-based: how well the answer is entailed by context
  Citation Precision — fraction of cited functions that exist in chunk_index
  Citation Recall    — fraction of golden citations present in answer

CI integration
--------------
  run_evaluation() returns EvalReport.
  Exit code 1 if Recall@5 < RECALL_THRESHOLD or Faithfulness < FAITH_THRESHOLD.
  Run with: python -m eval.rag_evaluator --golden eval/golden.jsonl

RAGAS integration
-----------------
  If ragas is installed, also computes context_precision, answer_relevancy.
"""

from __future__ import annotations

import json
import logging
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Thresholds for CI gate
# ---------------------------------------------------------------------------
RECALL_AT_5_THRESHOLD    = 0.70
FAITHFULNESS_THRESHOLD   = 0.65
CITATION_PREC_THRESHOLD  = 0.60

# ---------------------------------------------------------------------------
# Golden dataset schema
# Each line in golden.jsonl:
# {
#   "id": "q001",
#   "question": "...",
#   "repo_owner": "...",
#   "repo_name": "...",
#   "reference_answer": "...",
#   "golden_chunk_ids": ["chunk_abc", "chunk_xyz"],   # optional
#   "golden_functions": ["Signer.sign", "Signer.unsign"]  # cited names
# }
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Result dataclasses
# ---------------------------------------------------------------------------

@dataclass
class QuestionResult:
    question_id: str
    question: str
    recall_at_5: float
    mrr_at_10: float
    ndcg_at_5: float
    bertscore_f1: float
    faithfulness: float
    citation_precision: float
    citation_recall: float
    answer: str
    retrieved_chunk_ids: list[str] = field(default_factory=list)
    # Which metrics this question can legitimately contribute to.  A metric
    # without ground truth is NOT scored (it is excluded from averages), so a
    # missing label can never show up as a good number.
    has_chunk_ground_truth: bool = False
    has_function_ground_truth: bool = False
    has_reference_answer: bool = False


@dataclass
class EvalReport:
    total_questions: int
    avg_recall_at_5: float
    avg_mrr_at_10: float
    avg_ndcg_at_5: float
    avg_bertscore_f1: float
    avg_faithfulness: float
    avg_citation_precision: float
    avg_citation_recall: float
    question_results: list[QuestionResult] = field(default_factory=list)
    ragas_scores: dict = field(default_factory=dict)
    passed_ci: bool = False
    failure_reasons: list[str] = field(default_factory=list)
    # Coverage — how many questions each metric average is actually based on.
    n_chunk_labeled: int = 0
    n_function_labeled: int = 0
    n_reference_labeled: int = 0
    questions_skipped: int = 0

    def summary(self) -> dict:
        return {
            "total_questions":      self.total_questions,
            "recall@5":             round(self.avg_recall_at_5, 3),
            "mrr@10":               round(self.avg_mrr_at_10, 3),
            "ndcg@5":               round(self.avg_ndcg_at_5, 3),
            "bertscore_f1":         round(self.avg_bertscore_f1, 3),
            "faithfulness":         round(self.avg_faithfulness, 3),
            "citation_precision":   round(self.avg_citation_precision, 3),
            "citation_recall":      round(self.avg_citation_recall, 3),
            "labeled_questions": {
                "retrieval (chunk ids)":  self.n_chunk_labeled,
                "citation (functions)":   self.n_function_labeled,
                "reference answer":       self.n_reference_labeled,
            },
            "questions_skipped":    self.questions_skipped,
            "passed_ci":            self.passed_ci,
            "failure_reasons":      self.failure_reasons,
            "ragas":                self.ragas_scores,
        }


# ---------------------------------------------------------------------------
# RAGEvaluator
# ---------------------------------------------------------------------------

class RAGEvaluator:
    """
    Offline evaluation harness for CodeAutopsy RAG pipeline.

    Usage::

        evaluator = RAGEvaluator(golden_path="eval/golden.jsonl")
        report = evaluator.evaluate()
        print(json.dumps(report.summary(), indent=2))
        sys.exit(0 if report.passed_ci else 1)
    """

    def __init__(self, golden_path: str = "eval/golden.jsonl"):
        self._golden_path = Path(golden_path)
        self._golden: list[dict] = []
        self._load_golden()

    # ------------------------------------------------------------------
    # Loading
    # ------------------------------------------------------------------

    def _load_golden(self) -> None:
        if not self._golden_path.exists():
            logger.warning("Golden dataset not found at %s", self._golden_path)
            return
        with open(self._golden_path, encoding="utf-8") as f:
            for lineno, line in enumerate(f, start=1):
                line = line.strip()
                if not line or line.startswith("#"):      # blank / documentation line
                    continue
                try:
                    self._golden.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    # A silently skipped row would shrink the benchmark unnoticed.
                    raise ValueError(f"{self._golden_path}:{lineno}: invalid JSON ({exc})") from exc
        logger.info("Loaded %d golden Q&A pairs", len(self._golden))

    # ------------------------------------------------------------------
    # Main evaluation
    # ------------------------------------------------------------------

    def evaluate(self, pipeline=None) -> EvalReport:
        """
        Run evaluation over all golden examples.

        Args
        ----
        pipeline : RAGPipeline or None
            If None, the evaluator will instantiate one per repo in the golden set.
        """
        if not self._golden:
            logger.error("No golden data — cannot evaluate")
            return EvalReport(0, 0, 0, 0, 0, 0, 0, 0, passed_ci=False,
                              failure_reasons=["No golden data"])

        q_results: list[QuestionResult] = []
        skipped = 0
        pipelines: dict[str, object] = {}

        for item in self._golden:
            repo_key = f"{item['repo_owner']}__{item['repo_name']}"

            # Get or create pipeline (an explicitly passed pipeline wins; it used to be ignored)
            if pipeline is not None:
                pipelines[repo_key] = pipeline
            if repo_key not in pipelines:
                pipelines[repo_key] = self._build_pipeline(
                    item['repo_owner'], item['repo_name']
                )

            pipe = pipelines[repo_key]
            if pipe is None:
                skipped += 1            # reported + fails the CI gate (see _ci_gate)
                continue

            result = self._evaluate_single(item, pipe)
            q_results.append(result)

        if not q_results:
            return EvalReport(0, 0, 0, 0, 0, 0, 0, 0, passed_ci=False,
                              failure_reasons=["All pipelines failed to initialize"])

        # Aggregate. Each metric is averaged only over the questions that have
        # ground truth for it; unlabeled questions are excluded, not scored 1.0.
        def _avg(rows, attr):
            return sum(getattr(r, attr) for r in rows) / len(rows) if rows else 0.0

        chunk_rows = [r for r in q_results if r.has_chunk_ground_truth]
        func_rows  = [r for r in q_results if r.has_function_ground_truth]
        ref_rows   = [r for r in q_results if r.has_reference_answer]
        report = EvalReport(
            total_questions       = len(q_results),
            avg_recall_at_5       = _avg(chunk_rows, "recall_at_5"),
            avg_mrr_at_10         = _avg(chunk_rows, "mrr_at_10"),
            avg_ndcg_at_5         = _avg(chunk_rows, "ndcg_at_5"),
            avg_bertscore_f1      = _avg(ref_rows, "bertscore_f1"),
            avg_faithfulness      = _avg(q_results, "faithfulness"),
            avg_citation_precision= _avg(func_rows, "citation_precision"),
            avg_citation_recall   = _avg(func_rows, "citation_recall"),
            question_results      = q_results,
            n_chunk_labeled       = len(chunk_rows),
            n_function_labeled    = len(func_rows),
            n_reference_labeled   = len(ref_rows),
            questions_skipped     = skipped,
        )

        # RAGAS (optional)
        report.ragas_scores = self._run_ragas(q_results, self._golden)

        # CI gate
        report.passed_ci, report.failure_reasons = self._ci_gate(report)

        logger.info(
            "Evaluation complete: Recall@5=%.3f Faith=%.3f CI=%s",
            report.avg_recall_at_5, report.avg_faithfulness, report.passed_ci,
        )
        return report

    # ------------------------------------------------------------------
    # Single-question evaluation
    # ------------------------------------------------------------------

    def _evaluate_single(self, item: dict, pipeline) -> QuestionResult:
        question   = item["question"]
        golden_ids = set(self._golden_ids_for(item))
        golden_fns = set(item.get("golden_functions", []))
        reference  = item.get("reference_answer", "")

        try:
            response = pipeline.ask(question)
            answer   = response.answer
            retrieved_ids = [c.chunk_id for c in
                             getattr(response, '_primary_chunks', [])]
            cited_names   = {c.function_name for c in response.citations if c.function_name}
        except Exception as exc:
            logger.warning("Pipeline failed for Q='%s': %s", question[:50], exc)
            return QuestionResult(
                question_id=item.get("id", "?"),
                question=question,
                recall_at_5=0.0, mrr_at_10=0.0, ndcg_at_5=0.0,
                bertscore_f1=0.0, faithfulness=0.0,
                citation_precision=0.0, citation_recall=0.0,
                answer="[ERROR]",
                has_chunk_ground_truth=bool(golden_ids),
                has_function_ground_truth=bool(golden_fns),
                has_reference_answer=bool(reference),
            )

        # Retrieval metrics
        recall5 = self._recall_at_k(retrieved_ids, golden_ids, k=5)
        mrr10   = self._mrr_at_k(retrieved_ids, golden_ids, k=10)
        ndcg5   = self._ndcg_at_k(retrieved_ids, golden_ids, k=5)

        # Generation metrics
        bertscore   = self._bertscore(answer, reference)
        faithfulness = self._faithfulness_score(answer, getattr(response, '_context_text', ''))

        # Citation metrics
        citation_prec = self._citation_precision(cited_names, golden_fns)
        citation_rec  = self._citation_recall(cited_names, golden_fns)

        return QuestionResult(
            question_id=item.get("id", "?"),
            question=question,
            recall_at_5=recall5,
            mrr_at_10=mrr10,
            ndcg_at_5=ndcg5,
            bertscore_f1=bertscore,
            faithfulness=faithfulness,
            citation_precision=citation_prec,
            citation_recall=citation_rec,
            answer=answer,
            retrieved_chunk_ids=retrieved_ids,
            has_chunk_ground_truth=bool(golden_ids),
            has_function_ground_truth=bool(golden_fns),
            has_reference_answer=bool(reference),
        )

    # ------------------------------------------------------------------
    # Ground-truth resolution
    # ------------------------------------------------------------------

    @staticmethod
    def _chunk_rows_for(repo_owner: str, repo_name: str) -> Optional[list[dict]]:
        """chunks.jsonl rows of a locally chunked repo, or None when unavailable."""
        try:
            sys.path.insert(0, str(Path(__file__).parent.parent))
            from config import DATA_DIR
            path = Path(DATA_DIR) / f"{repo_owner}__{repo_name}" / "chunks" / "chunks.jsonl"
            with open(path, encoding="utf-8") as f:
                return [json.loads(line) for line in f if line.strip()]
        except (ImportError, OSError, ValueError):
            return None

    def _golden_ids_for(self, item: dict) -> list[str]:
        """Golden chunk_ids for a question, preferring the stable refs over stored UUIDs.

        ``golden_chunk_ids`` is a snapshot that goes stale on every re-chunk, which would
        silently turn correct retrieval into recall 0.  When ``golden_chunk_refs`` exist
        and the repo's chunks are available, IDs are resolved from the refs; if any ref
        fails to resolve, a warning is logged and the stored snapshot is used instead.
        """
        stored = list(item.get("golden_chunk_ids", []))
        refs = item.get("golden_chunk_refs")
        if not refs:
            return stored
        rows = self._chunk_rows_for(item.get("repo_owner", ""), item.get("repo_name", ""))
        if rows is None:
            return stored
        ids, problems = resolve_golden_chunk_ids(item, rows)
        if problems:
            logger.warning("Golden refs for %s did not fully resolve (%s); using stored ids", item.get("id"), problems[:2])
            return stored
        return ids

    # ------------------------------------------------------------------
    # Metric implementations
    # ------------------------------------------------------------------

    @staticmethod
    def _recall_at_k(retrieved: list[str], golden: set[str], k: int) -> float:
        if not golden:
            return 0.0      # no ground truth => no evidence; callers must also exclude it
        top_k = set(retrieved[:k])
        return len(top_k & golden) / len(golden)

    @staticmethod
    def _mrr_at_k(retrieved: list[str], golden: set[str], k: int) -> float:
        for rank, cid in enumerate(retrieved[:k], start=1):
            if cid in golden:
                return 1.0 / rank
        return 0.0

    @staticmethod
    def _ndcg_at_k(retrieved: list[str], golden: set[str], k: int) -> float:
        def dcg(ids):
            return sum(
                (1 if cid in golden else 0) / math.log2(rank + 1)
                for rank, cid in enumerate(ids, start=1)
            )
        actual_dcg = dcg(retrieved[:k])
        ideal_dcg  = dcg(list(golden)[:k])   # best possible ordering
        return actual_dcg / ideal_dcg if ideal_dcg > 0 else 0.0

    @staticmethod
    def _bertscore(hypothesis: str, reference: str) -> float:
        """BERTScore F1. Falls back to simple word overlap if bert_score unavailable."""
        if not reference:
            return 0.0
        try:
            from bert_score import score as bert_score  # type: ignore
            P, R, F = bert_score(
                [hypothesis], [reference],
                lang="en", verbose=False, rescale_with_baseline=True,
            )
            return float(F[0])
        except ImportError:
            # Fallback: Jaccard word overlap
            hyp_words = set(hypothesis.lower().split())
            ref_words = set(reference.lower().split())
            if not ref_words:
                return 0.0
            overlap = hyp_words & ref_words
            prec = len(overlap) / len(hyp_words) if hyp_words else 0
            rec  = len(overlap) / len(ref_words)
            if prec + rec == 0:
                return 0.0
            return 2 * prec * rec / (prec + rec)

    @staticmethod
    def _faithfulness_score(answer: str, context: str) -> float:
        """
        NLI faithfulness. Falls back to lexical overlap if NLI unavailable.
        """
        if not context or not answer.strip():
            return 0.0   # nothing to verify against / nothing to verify: no evidence of faithfulness

        try:
            from sentence_transformers import CrossEncoder  # type: ignore
            nli = CrossEncoder("cross-encoder/nli-deberta-v3-small", max_length=512)
            import re
            sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', answer) if len(s.strip()) > 20]
            if not sentences:
                raise ValueError("no checkable sentences")   # use the lexical fallback below
            ctx = context[:2000]
            pairs = [(ctx, s) for s in sentences]
            scores = nli.predict(pairs, apply_softmax=True)
            entail_scores = [float(s[2]) for s in scores]   # index 2 = entailment
            return sum(e > 0.55 for e in entail_scores) / len(entail_scores)
        except Exception:
            # Lexical overlap fallback
            ctx_words = set(context.lower().split())
            ans_words = set(answer.lower().split())
            if not ans_words:
                return 0.0
            return len(ans_words & ctx_words) / len(ans_words)

    @staticmethod
    def _citation_precision(cited: set[str], golden: set[str]) -> float:
        if not cited or not golden:
            return 0.0
        return len(cited & golden) / len(cited)

    @staticmethod
    def _citation_recall(cited: set[str], golden: set[str]) -> float:
        if not golden or not cited:
            return 0.0
        return len(cited & golden) / len(golden)

    # ------------------------------------------------------------------
    # RAGAS integration
    # ------------------------------------------------------------------

    @staticmethod
    def _run_ragas(q_results: list[QuestionResult], golden: list[dict]) -> dict:
        try:
            from ragas import evaluate as ragas_eval  # type: ignore
            from ragas.metrics import (  # type: ignore
                context_precision, answer_relevancy, faithfulness as ragas_faith
            )
            from datasets import Dataset  # type: ignore

            data = {
                "question":  [r.question for r in q_results],
                "answer":    [r.answer for r in q_results],
                "contexts":  [[""] for _ in q_results],  # placeholder
                "ground_truth": [
                    g.get("reference_answer", "") for g in golden
                    if any(r.question == g["question"] for r in q_results)
                ],
            }
            dataset = Dataset.from_dict(data)
            result = ragas_eval(
                dataset,
                metrics=[context_precision, answer_relevancy, ragas_faith],
            )
            return result.to_pandas().mean().to_dict()
        except ImportError:
            return {"note": "ragas not installed — pip install ragas"}
        except Exception as exc:
            logger.warning("RAGAS evaluation failed: %s", exc)
            return {"note": f"RAGAS failed: {exc}"}

    # ------------------------------------------------------------------
    # CI gate
    # ------------------------------------------------------------------

    @staticmethod
    def _ci_gate(report: EvalReport) -> tuple[bool, list[str]]:
        failures = []
        # A gate that averages over nothing proves nothing: require real labels.
        if report.n_chunk_labeled == 0:
            failures.append("No question has golden_chunk_ids — retrieval metrics are unmeasured")
        if report.n_function_labeled == 0:
            failures.append("No question has golden_functions — citation metrics are unmeasured")
        if report.questions_skipped:
            failures.append(f"{report.questions_skipped} question(s) skipped (pipeline failed to initialise)")
        if report.avg_recall_at_5 < RECALL_AT_5_THRESHOLD:
            failures.append(
                f"Recall@5 {report.avg_recall_at_5:.3f} < threshold {RECALL_AT_5_THRESHOLD}"
            )
        if report.avg_faithfulness < FAITHFULNESS_THRESHOLD:
            failures.append(
                f"Faithfulness {report.avg_faithfulness:.3f} < threshold {FAITHFULNESS_THRESHOLD}"
            )
        if report.avg_citation_precision < CITATION_PREC_THRESHOLD:
            failures.append(
                f"CitationPrecision {report.avg_citation_precision:.3f} < threshold {CITATION_PREC_THRESHOLD}"
            )
        return len(failures) == 0, failures

    # ------------------------------------------------------------------
    # Pipeline builder
    # ------------------------------------------------------------------

    @staticmethod
    def _build_pipeline(repo_owner: str, repo_name: str):
        try:
            sys.path.insert(0, str(Path(__file__).parent.parent))
            from rag.rag_pipeline import RAGPipeline
            return RAGPipeline(repo_owner, repo_name)
        except Exception as exc:
            logger.error("Could not build pipeline for %s/%s: %s", repo_owner, repo_name, exc)
            return None


# ---------------------------------------------------------------------------
# Ground-truth verification
# ---------------------------------------------------------------------------

def chunk_ref(c: dict) -> str:
    """Stable identity of a chunk: ``qualified_name|file:start-end|chunk_type[#subchunk_index]``.

    Unlike ``chunk_id`` (a UUID generated every time the repo is chunked) this only
    changes when the chunk's content location really changes.
    """
    ref = f'{c["qualified_name"]}|{c["file_path"]}:{c["start_line"]}-{c["end_line"]}|{c["chunk_type"]}'
    sub = c.get("subchunk_index")
    return ref + (f"#{sub}" if str(sub) not in ("None", "") else "")


def resolve_golden_chunk_ids(row: dict, chunk_rows: list[dict]) -> tuple[list[str], list[str]]:
    """Map a golden row's stable ``golden_chunk_refs`` to the CURRENT chunk_ids.

    Returns ``(ids, problems)``.  A ref that matches no chunk, or more than one,
    is reported as a problem (never guessed), and ``ids`` is then incomplete.
    """
    by_ref: dict[str, list[str]] = {}
    for c in chunk_rows:
        by_ref.setdefault(chunk_ref(c), []).append(c["chunk_id"])
    ids: list[str] = []
    problems: list[str] = []
    for ref in row.get("golden_chunk_refs", []):
        hits = by_ref.get(ref, [])
        if len(hits) == 1:
            ids.append(hits[0])
        else:
            problems.append(f'{row.get("id", "?")}: ref {ref!r} matches {len(hits)} chunks (need exactly 1)')
    return ids, problems


def find_golden_problems(golden: list[dict], chunk_rows: list[dict], check_ids: bool = True) -> list[str]:
    """Check golden ground truth against the repo's real chunks; return problems.

    Why: ground truth is only meaningful if it points at real chunks.  Checked per row:

    * every ``golden_chunk_refs`` entry resolves to exactly one chunk;
    * (``check_ids=True``) every ``golden_chunk_ids`` entry exists, is parallel to the
      refs and still names the same chunk.  chunk_ids are UUIDs regenerated on every
      chunking run, so they go stale after a re-chunk (this really happened: the
      older ``test_phase3`` re-chunks the real itsdangerous data) — callers that only
      care about the stable truth pass ``check_ids=False``; the evaluator itself
      resolves IDs from refs at run time;
    * every ``golden_functions`` entry is the qualified name of at least one chunk.

    Args:
        golden:     rows of golden.jsonl for ONE repository.
        chunk_rows: parsed lines of that repository's chunks.jsonl.
        check_ids:  also require the stored ``golden_chunk_ids`` snapshot to be current.
    """
    by_id = {c["chunk_id"]: c for c in chunk_rows}
    names = {c.get("qualified_name") for c in chunk_rows}
    problems: list[str] = []
    for row in golden:
        qid = row.get("id", "?")
        ids, refs = row.get("golden_chunk_ids", []), row.get("golden_chunk_refs")
        if refs is not None:
            problems.extend(resolve_golden_chunk_ids(row, chunk_rows)[1])
        if check_ids:
            for cid in ids:
                if cid not in by_id:
                    problems.append(f"{qid}: golden_chunk_id {cid} not found in chunks")
            if refs is not None:
                if len(refs) != len(ids):
                    problems.append(f"{qid}: golden_chunk_refs ({len(refs)}) not parallel to golden_chunk_ids ({len(ids)})")
                else:
                    for cid, ref in zip(ids, refs):
                        if cid in by_id and chunk_ref(by_id[cid]) != ref:
                            problems.append(f"{qid}: chunk {cid} is now {chunk_ref(by_id[cid])!r}, golden says {ref!r}")
        for fn in row.get("golden_functions", []):
            if fn not in names:
                problems.append(f"{qid}: golden function {fn!r} is not a chunk qualified_name")
    return problems


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="CodeAutopsy RAG Evaluator")
    parser.add_argument("--golden", default="eval/golden.jsonl", help="Path to golden dataset")
    parser.add_argument("--output", default=None, help="Path to write JSON report")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    evaluator = RAGEvaluator(golden_path=args.golden)
    report = evaluator.evaluate()

    print("\n" + "=" * 60)
    print("EVALUATION REPORT")
    print("=" * 60)
    print(json.dumps(report.summary(), indent=2))

    if args.output:
        with open(args.output, "w") as f:
            json.dump(report.summary(), f, indent=2)
        print(f"\nReport saved to {args.output}")

    sys.exit(0 if report.passed_ci else 1)
