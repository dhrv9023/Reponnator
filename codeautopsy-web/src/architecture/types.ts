/**
 * architecture/types.ts — the view model sent by GET /api/architecture (codeautopsy/architecture/models.py).
 *
 * The frontend draws this and nothing else: it never reads the RepoBlueprint and never adds nodes or arrows.
 * All strings come from analysed repositories and are untrusted. They are only ever rendered as React text.
 */

export type ViewName = 'components' | 'context' | 'flow' | 'deployment';
export type Resolution = 'established' | 'mixed' | 'inferred';
export type Layer = 'runtime' | 'automation';
export type Category =
  | 'component' | 'module' | 'symbol' | 'entry' | 'interface' | 'data' | 'messaging' | 'external'
  | 'internal_endpoint' | 'unknown_destination' | 'infrastructure' | 'automation' | 'collapsed';

export interface SourceLink { file: string; start_line: number | null; end_line: number | null; url: string | null }
export interface SymbolRef { id: string; name: string; kind: string; source: SourceLink; links: number }

/** One kind of fact inside an arrow. An arrow can consist of several, with different states. */
export interface Part { type: string; resolution: 'established' | 'inferred'; rule: string; meaning: string; count: number }

export interface ViewNode {
  id: string; label: string; sub: string; kind: string; category: Category; parent: string | null;
  is_group: boolean; expandable: boolean; layer: Layer; resolution: Resolution; confidence: number; strength: string;
  description: string | null; facts: { label: string; value: string }[]; sources: SourceLink[]; sources_total: number;
  symbols: SymbolRef[]; symbols_total: number; contains: string[]; warnings: string[]; provenance: string[];
  evidence_ids: string[]; evidence_total: number;
  attributes: { hidden?: number; unresolved?: number; entry_ids?: string[] } & Record<string, unknown>;
}

export interface ViewEdge {
  id: string; source: string; target: string; label: string; types: string[]; resolution: Resolution;
  confidence: number; strength: string; parts: Part[]; relationship_ids: string[]; relationships_total: number;
  evidence_ids: string[]; evidence_total: number; line: number | null;
}

export interface Uncertainty {
  kind: 'ambiguous' | 'unresolved' | 'unknown' | 'library'; title: string; detail: string; node: string | null; count: number;
  candidates: { label: string; source: SourceLink | null }[]; sources: SourceLink[]; evidence_ids: string[];
}

export interface Evidence {
  id: string; artifact: string; producer: string; schema_version: number | null; record_id: string; rule: string;
  meaning: string | null; provenance: string; confidence: number; strength: string; source: SourceLink | null;
}

export interface EntryOption { id: string; label: string; type: string; file: string; verified: boolean; context: string; reaches: number; functions: number }

export interface ArchitectureView {
  meta: {
    owner: string; name: string; blueprint_schema: number; blueprint_hash: string; blueprint_status: 'complete' | 'partial';
    snapshot: { status: string; pinned: boolean; commit_sha: string | null; url: string; warning: string | null };
    view: ViewName; view_version: number; title: string; statement: string; warnings: string[]; omitted: string[];
    node_count: number; edge_count: number;
  };
  nodes: ViewNode[]; edges: ViewEdge[]; uncertainties: Uncertainty[]; uncertainties_total: number;
  evidence: Record<string, Evidence>; expanded: string[]; entries: EntryOption[]; entry: string | null; layers: Layer[]; layer: Layer | null;
}

export interface ViewQuery { view: ViewName; expanded?: string[] | null; entry?: string | null; layer?: Layer | null }
export interface SearchHit { label: string; kind: string; where: string; view: ViewName; node: string; expanded: string[]; entry?: string; symbol?: string }
export interface Excerpt { evidence_id: string; source: SourceLink; first_line: number; lines: string[]; truncated: boolean }

/** What is selected on the canvas. */
export type Selection = { kind: 'node' | 'edge'; id: string } | null;
