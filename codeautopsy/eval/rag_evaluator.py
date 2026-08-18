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
            for line in f:
                line = line.strip()
                if line:
                    self._golden.append(json.loads(line))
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
        pipelines: dict[str, object] = {}

        for item in self._golden:
            repo_key = f"{item['repo_owner']}__{item['repo_name']}"

            # Get or create pipeline
            if repo_key not in pipelines:
                pipelines[repo_key] = self._build_pipeline(
                    item['repo_owner'], item['repo_name']
                )

            pipe = pipelines[repo_key]
            if pipe is None:
                continue

            result = self._evaluate_single(item, pipe)
            q_results.append(result)

        if not q_results:
            return EvalReport(0, 0, 0, 0, 0, 0, 0, 0, passed_ci=False,
                              failure_reasons=["All pipelines failed to initialize"])

        # Aggregate
        n = len(q_results)
        report = EvalReport(
            total_questions       = n,
            avg_recall_at_5       = sum(r.recall_at_5 for r in q_results) / n,
            avg_mrr_at_10         = sum(r.mrr_at_10 for r in q_results) / n,
            avg_ndcg_at_5         = sum(r.ndcg_at_5 for r in q_results) / n,
            avg_bertscore_f1      = sum(r.bertscore_f1 for r in q_results) / n,
            avg_faithfulness      = sum(r.faithfulness for r in q_results) / n,
            avg_citation_precision= sum(r.citation_precision for r in q_results) / n,
            avg_citation_recall   = sum(r.citation_recall for r in q_results) / n,
            question_results      = q_results,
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
        golden_ids = set(item.get("golden_chunk_ids", []))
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
        )

    # ------------------------------------------------------------------
    # Metric implementations
    # ------------------------------------------------------------------

    @staticmethod
    def _recall_at_k(retrieved: list[str], golden: set[str], k: int) -> float:
        if not golden:
            return 1.0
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
            return 1.0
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
                return 1.0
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
        if not context:
            return 0.5   # can't verify without context

        try:
            from sentence_transformers import CrossEncoder  # type: ignore
            nli = CrossEncoder("cross-encoder/nli-deberta-v3-small", max_length=512)
            import re
            sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', answer) if len(s.strip()) > 20]
            if not sentences:
                return 1.0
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
                return 1.0
            return len(ans_words & ctx_words) / len(ans_words)

    @staticmethod
    def _citation_precision(cited: set[str], golden: set[str]) -> float:
        if not cited:
            return 0.0
        if not golden:
            return 1.0
        return len(cited & golden) / len(cited)

    @staticmethod
    def _citation_recall(cited: set[str], golden: set[str]) -> float:
        if not golden:
            return 1.0
        if not cited:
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
