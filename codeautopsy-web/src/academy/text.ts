/** Plain-text view of blocks — used to build the search index (kept out of blocks.tsx so that file only exports components). */
import type { Block } from './types';

/** Plain-text view of a block — used to build the search index (no markup, no JSX). */
export function blockText(b: Block): string {
  switch (b.t) {
    case 'h2': case 'h3': case 'p': return b.text;
    case 'ul': case 'ol': return b.items.join(' ');
    case 'code': return b.code;
    case 'callout': return `${b.title} ${b.text}`;
    case 'diagram': return JSON.stringify(b.diagram);
    case 'table': return [...b.head, ...b.rows.flat()].join(' ');
    case 'details': return `${b.summary} ${b.blocks.map(blockText).join(' ')}`;
    case 'qa': return b.items.map((i) => `${i.q} ${i.a}`).join(' ');
    // Quiz answers are deliberately NOT indexed: search must not leak them.
    case 'quiz': return b.items.map((i) => i.q).join(' ');
    case 'roadmap': return 'roadmap status dependencies';
  }
}
