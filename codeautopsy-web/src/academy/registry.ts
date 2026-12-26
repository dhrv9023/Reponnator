/**
 * academy/registry.ts — the ordered list of pages + the search index.
 *
 * Adding a phase page = add a content file and one line in PAGES below.
 * When a phase is implemented, its content file is rewritten to describe the real
 * code and `status` flips to 'implemented' (the roadmap and the sidebar groups follow).
 */
import type { Page } from './types';
import { blockText } from './text';
import { overview } from './content/overview';
import { phase0 } from './content/phase0';
import { phase1a } from './content/phase1a';
import { phase1b } from './content/phase1b';
import { phase2 } from './content/phase2';
import { phase3 } from './content/phase3';
import { phase4 } from './content/phase4';
import { phase5 } from './content/phase5';
import { aiEngineering } from './content/aiEngineering';
import { reliability } from './content/reliability';
import { product } from './content/product';
import { llm } from './content/llm';
import { architectureExperience } from './content/architectureExperience';
import { reranker } from './content/reranker';
import { futurePages } from './content/future';
import { roadmap } from './content/roadmap';

export const PAGES: Page[] = [overview, roadmap, phase0, phase1a, phase1b, phase2, phase3, phase4, phase5, reranker, product, aiEngineering, reliability, llm, architectureExperience, ...futurePages];
export const PAGE_BY_SLUG = new Map(PAGES.map((p) => [p.slug, p]));
/** Sidebar groups. Every page is in exactly one; reading order inside a group follows PAGES. */
const START = ['overview', 'ai-engineering', 'roadmap'];
const groupOf = (p: Page) => (START.includes(p.slug) ? 'Start here' : p.status === 'planned' ? 'Planned' : p.slug.startsWith('phase-') ? 'How it was built' : 'Further topics');
export const GROUPS = ['Start here', 'How it was built', 'Further topics', 'Planned']
  .map((title) => ({ title, pages: PAGES.filter((p) => groupOf(p) === title) }))
  .filter((g) => g.pages.length > 0);
export const DEFAULT_SLUG = 'overview';

type Entry = { slug: string; pageNav: string; id: string; heading: string; text: string; lower: string };

/** One entry per section (text between consecutive h2 headings), so hits can deep-link. */
const INDEX: Entry[] = PAGES.flatMap((page) => {
  const entries: Entry[] = [];
  let id = '';
  let heading = '';
  let buf: string[] = [page.title, page.summary];
  const flush = () => {
    const text = buf.join(' ').replace(/\s+/g, ' ');
    entries.push({ slug: page.slug, pageNav: page.nav, id, heading, text, lower: text.toLowerCase() });
  };
  for (const b of page.blocks) {
    if (b.t === 'h2') { flush(); id = b.id; heading = b.text; buf = [b.text]; } else buf.push(blockText(b));
  }
  flush();
  return entries;
});

export type SearchHit = { slug: string; pageNav: string; id: string; heading: string; snippet: string };

/** Every whitespace-separated term must appear in the section (AND semantics, case-insensitive). */
export function search(query: string, limit = 12): SearchHit[] {
  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  const hits: SearchHit[] = [];
  for (const e of INDEX) {
    if (!terms.every((t) => e.lower.includes(t))) continue;
    const at = e.lower.indexOf(terms[0]);
    const start = Math.max(0, at - 50);
    hits.push({ slug: e.slug, pageNav: e.pageNav, id: e.id, heading: e.heading, snippet: `${start > 0 ? '…' : ''}${e.text.slice(start, start + 140)}…` });
    if (hits.length >= limit) break;
  }
  return hits;
}
