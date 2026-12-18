/**
 * academy/types.ts — data model for the Engineering Academy.
 *
 * The Academy is *static content* (no LLM call, works offline): every page is a
 * `Page` made of typed `Block`s that `blocks.tsx` renders. Keeping content as
 * data (not hand-written JSX) is what makes search, the table of contents and
 * the roadmap possible: they are all computed from the same blocks.
 */

/** Whether the code described on a page exists today. Never mark `planned` pages as implemented. */
export type PhaseStatus = 'implemented' | 'planned';

export type DiagramNode = {
  title: string;
  sub?: string;
  /** Visual emphasis only. `bad` = the broken thing, `good` = the fixed thing. */
  tone?: 'default' | 'bad' | 'good' | 'info';
};

export type GraphNode = { id: string; x: number; y: number; label: string; tone?: 'default' | 'bad' | 'good' };
export type GraphEdge = { from: string; to: string; dashed?: boolean; label?: string };

export type Diagram =
  /** Left-to-right (wraps) chain: A → B → C. Used for data flow. */
  | { kind: 'flow'; caption?: string; nodes: DiagramNode[] }
  /** Two columns, "before" vs "after". */
  | { kind: 'compare'; caption?: string; before: { title: string; nodes: DiagramNode[] }; after: { title: string; nodes: DiagramNode[] } }
  /** Stacked layers, top to bottom. */
  | { kind: 'layers'; caption?: string; layers: DiagramNode[] }
  /** Small SVG node-edge graph for teaching graph concepts. */
  | { kind: 'graph'; caption?: string; width: number; height: number; nodes: GraphNode[]; edges: GraphEdge[] };

export type QA = { q: string; a: string; level?: 'basic' | 'intermediate' | 'follow-up' };

export type Block =
  | { t: 'h2'; text: string; id: string }
  | { t: 'h3'; text: string }
  | { t: 'p'; text: string }
  | { t: 'ul'; items: string[] }
  | { t: 'ol'; items: string[] }
  | { t: 'code'; lang: 'python' | 'typescript' | 'json' | 'bash' | 'text'; title?: string; code: string }
  | { t: 'callout'; tone: 'info' | 'warn' | 'danger' | 'success' | 'planned'; title: string; text: string }
  | { t: 'diagram'; diagram: Diagram }
  | { t: 'table'; head: string[]; rows: string[][] }
  | { t: 'details'; summary: string; blocks: Block[] }
  | { t: 'qa'; items: QA[] }
  | { t: 'quiz'; items: { q: string; a: string }[] }
  | { t: 'roadmap' };

export type Page = {
  slug: string;
  title: string;
  /** Short label for the sidebar. */
  nav: string;
  status: PhaseStatus;
  /** One-line summary shown in the roadmap and in search results. */
  summary: string;
  /** Slugs of pages that must be done first (drives the roadmap dependency list). */
  requires: string[];
  /** When the page was last synced with the real code (YYYY-MM-DD). Planned pages: ''. */
  syncedWith?: string;
  blocks: Block[];
};
