/**
 * Planned phases (6–8). These pages describe INTENT, not code: every one carries a
 * "Planned — not implemented" banner. When a phase is really implemented, replace its
 * entry with a full content file (like phase0.ts) written from the actual code and tests.
 */
import type { Page } from '../types';
import { callout, h2, p, table, ul } from '../h';

type Planned = {
  slug: string; nav: string; title: string; summary: string; requires: string[];
  problem: string[];      // evidence from the audit (verified findings)
  objective: string;
  approach: string[];
  prerequisites: string[];
  acceptance: string[];
  risks: string[];
  willTeach: string[];    // concepts the full page will teach once implemented
};

function planned(x: Planned): Page {
  return {
    slug: x.slug, nav: x.nav, title: x.title, summary: x.summary, status: 'planned', requires: x.requires,
    blocks: [
      callout('planned', 'Planned — NOT implemented yet', 'Ye page sirf plan batata hai. Is phase ka koi code repo mein nahi hai, isliye yahan koi test result ya code walkthrough nahi hai. Implementation ke baad ye page real code, tests aur interview material ke saath dobara likha jaayega.'),
      h2('Problem (audit se verified evidence)', 'problem'),
      ul(...x.problem),
      h2('Expected objective', 'objective'),
      p(x.objective),
      h2('Proposed technical approach', 'approach'),
      ul(...x.approach),
      h2('Prerequisites', 'prerequisites'),
      ul(...x.prerequisites.map((r) => r)),
      h2('Expected acceptance criteria', 'acceptance'),
      ul(...x.acceptance),
      h2('Risks / regression concerns', 'risks'),
      ul(...x.risks),
      h2('Concepts ye page implementation ke baad sikhayega', 'teach'),
      ul(...x.willTeach),
      table(['Section', 'Status'], ['Concepts from scratch', 'Not written (needs real code)'], ['Code walkthrough', 'Not written (no code yet)'], ['Test results', 'None — nothing to test yet'], ['Interview Q&A', 'Written after implementation']),
    ],
  };
}

export const futurePages: Page[] = [
  planned({
    slug: 'phase-6', nav: 'Phase 6 · RAG integration', title: 'Phase 6 — RAG Integration',
    summary: 'Blueprint se component/symbol/flow retrieval, graph expansion aur line-level citations.', requires: ['phase-3'],
    problem: ['Graph expansion Phase 0 se pehle khaali graph par chal raha tha; quality asar unmeasured.', 'Do retrievers (`retriever.py`, `hybrid_retriever.py`) mein duplicated BM25/graph logic.', 'Citations file-level; line ranges ka verification nahi.', 'Faithfulness guard sirf ek chhote set (39 sentences) par naapa gaya hai.'],
    objective: 'Architecture-specific questions ko component/flow-level evidence se answer karna, precise citations ke saath.',
    approach: ['Blueprint se component/flow chunks index karna', 'Symbol retrieval stable symbol IDs se', 'Citation = file + line range; verify against source', 'Faithfulness thresholds ko evaluation se tune karna'],
    prerequisites: ['Phase 3', 'Phase 7 ka retrieval benchmark (measure before/after)'],
    acceptance: ['Architecture golden questions par Recall@k/citation accuracy baseline se behtar (Phase 7 numbers)', 'Citations ke line ranges source se verify'],
    risks: ['Index size/latency', 'Chunk ID stability (golden refs)'],
    willTeach: ['Retrieval over structured knowledge', 'Citation verification', 'Faithfulness metrics'],
  }),
  planned({
    slug: 'phase-7', nav: 'Phase 7 · Evaluation & gates', title: 'Phase 7 — Automated Evaluation and Quality Gates',
    summary: 'Multi-repo benchmark: component/relationship precision-recall, citations, unsupported claims, latency.', requires: ['phase-1a', 'phase-3'],
    problem: ['Architecture, diagram, story evaluation nahi hai.', 'Golden dataset: 1 repo, 5 questions; `golden_chunk_ids` UUIDs re-chunk par badalte hain.', 'Latency/throughput koi metric nahi.'],
    objective: 'Reproducible benchmark jo har change par regressions pakde.',
    approach: ['Multiple fixture repos + golden blueprints (hand-verified)', 'Metrics: component P/R, relationship P/R, entry-point accuracy, retrieval, citation correctness, unsupported-claim rate, evidence coverage, faithfulness, latency', 'CI quality gates; empty/unlabeled data par fail (Phase 1A ka principle)'],
    prerequisites: ['Phase 1A (honest evaluator)', 'Phase 3 (golden blueprints ke liye schema)'],
    acceptance: ['Benchmark ek command mein chale aur report de', 'Intentionally broken change gate fail kare (mutation check)', 'Labeled-coverage report mein dikhe'],
    risks: ['Golden labeling effort', 'Benchmark overfitting'],
    willTeach: ['Benchmark design', 'Metric validity', 'CI quality gates'],
  }),
  planned({
    slug: 'phase-8', nav: 'Phase 8 · Production hardening', title: 'Phase 8 — Production Hardening and AI Infrastructure',
    summary: 'Restart recovery, retries/timeouts, incremental indexing, concurrency, observability, security.', requires: ['phase-7'],
    problem: ['Source mein stale RUNNING jobs ka startup reconciliation nahi mila (suspected).', '`DELETE /api/repos/{repo_key}`: `DATA_DIR / repo_key` unsanitized, unauthenticated (suspected path traversal — safe dedicated test pending).', 'Dockerfile: single uvicorn process, root user, no healthcheck (suspected).', '`lru_cache(maxsize=8)` RAGPipeline singletons memory-heavy.'],
    objective: 'Concurrent repos aur restarts par reliable, observable, secure pipeline.',
    approach: ['Job reconciliation at startup; retry/timeout policies; GitHub/LLM rate-limit handling', 'Input validation (`repo_key` allow-list), auth or explicit local-only mode', 'Structured logging, tracing, metrics', 'Incremental indexing (sha-based)', 'Container hardening'],
    prerequisites: ['Phase 7 (regression safety net)'],
    acceptance: ['Restart test: running jobs reconcile', '`..`/malformed `repo_key` rejected (dedicated test on a temp dir, never real data)', 'Load test with N concurrent jobs within resource limits'],
    risks: ['Scope creep — har item ko measured problem se jodna', 'Security fixes API behaviour badal sakte hain'],
    willTeach: ['Job durability', 'Observability (logs, metrics, traces)', 'Input validation and path traversal', 'Resource management'],
  }),
];
