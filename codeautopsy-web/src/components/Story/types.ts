/**
 * Story/types.ts — the evidence-backed story as the API returns it (codeautopsy/story/schema.py, schema version 2).
 *
 * A story is claims; a claim cites facts; a fact cites references (blueprint evidence `ev_`/`be_`, README or manifest
 * lines `doc_`, analysis totals `an_`). Nothing here is generated in the browser.
 */

export type ClaimType = 'documented' | 'observed' | 'inferred' | 'not_established';
export type Strength = 'strong' | 'moderate' | 'limited' | 'none';
export type Support = 'supported' | 'partially_supported' | 'unsupported' | 'uncertain' | 'not_run';
export type ArchView = 'components' | 'context' | 'flow' | 'deployment';

export interface ViewRef { view: ArchView; node: string | null; edge: string | null; entry: string | null; expanded: string[]; label: string }

export interface Reference {
  id: string;
  kind: 'evidence' | 'doc' | 'analysis';
  label: string;
  file: string | null;
  start_line: number | null;
  end_line: number | null;
  quote: string | null;
  quote_sha: string | null;
  rule: string | null;
  provenance: string | null;
  confidence: number | null;
  source_url: string | null;
  view: ViewRef | null;
}

export interface Fact {
  id: string;
  kind: 'documented' | 'observed' | 'discrepancy' | 'gap';
  basis: 'established' | 'inferred' | 'none';
  topic: string;
  sections: string[];
  text: string;
  terms: string[];
  references: string[];
  entities: string[];
  views: ViewRef[];
}

export interface Claim {
  claim_id: string;
  section_id: string;
  text: string;
  claim_type: ClaimType;
  origin: 'model' | 'fact';
  fact_ids: string[];
  evidence_ids: string[];
  blueprint_refs: string[];
  views: ViewRef[];
  strength: Strength;
  check: { layer_a: 'passed'; layer_b: Support; layer_b_reason: string | null; notes: string[] };
  limitations: string[];
}

export interface Section { id: string; number: string; title: string; purpose: string; claims: Claim[]; links: ViewRef[]; note: string | null }

export interface RejectedClaim { section_id: string; text: string; claim_type: string; fact_ids: string[]; layer: 'A' | 'B'; reasons: string[] }

export interface Generation {
  mode: 'model' | 'facts_only'; fixture: boolean;
  provider: string | null;
  model: string | null;
  prompt_version: string;
  facts_version: number;
  started_at: string;
  duration_s: number;
  calls: Array<{ purpose: string; attempt: number; seconds: number; outcome: string; prompt_tokens?: number | null; completion_tokens?: number | null }>;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  verification: 'ran' | 'not_run' | 'failed';
  error: string | null;
  cache_key: string;
}

export interface Story {
  schema_version: 2;
  status: 'complete' | 'partial' | 'unverified' | 'facts_only';
  status_detail: string;
  repo: string;
  commit_sha: string | null;
  pinned: boolean;
  blueprint_hash: string;
  fact_sheet_digest: string;
  generation: Generation;
  sections: Section[];
  facts: Fact[];
  references: Record<string, Reference>;
  rejected: RejectedClaim[];
  counts: Record<string, number>;
}

export interface StoryEnvelope {
  available: boolean;
  is_current: boolean;
  stale_reasons: string[];
  legacy: boolean;
  story: Story | null;
  current_blueprint_hash: string | null;
  current_commit_sha: string | null;
  history: Array<{ generated_at: string; status: string; model: string | null; blueprint_hash: string; commit_sha: string | null; prompt_version: string }>;
}

export const TYPE_LABEL: Record<ClaimType, string> = {
  documented: 'Documented',
  observed: 'Observed in source',
  inferred: 'Inferred',
  not_established: 'Not established',
};

export const TYPE_HELP: Record<ClaimType, string> = {
  documented: 'What the README, a manifest or a docstring says. Not proof that the code does it.',
  observed: 'Found by static analysis in the code or configuration.',
  inferred: 'A reading of several facts that no single fact states. It may be wrong.',
  not_established: 'The analysis could not determine this.',
};

export const STRENGTH_LABEL: Record<Strength, string> = {
  strong: 'Strong evidence',
  moderate: 'Moderate evidence',
  limited: 'Limited evidence',
  none: 'No evidence either way',
};

export const SUPPORT_LABEL: Record<Support, string> = {
  supported: 'Support check: supported',
  partially_supported: 'Support check: partly supported',
  unsupported: 'Support check: unsupported',
  uncertain: 'Support check: uncertain',
  not_run: 'Support check: not run',
};
