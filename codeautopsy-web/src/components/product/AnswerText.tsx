/**
 * product/AnswerText.tsx — shows the small part of Markdown that language models use: paragraphs, lists, headings, bold,
 * `code` and fenced code. The text is untrusted: everything becomes React text, so HTML and links in it stay plain text.
 * A file or symbol that the answer names and that is one of its sources opens there, marked with the number of that source.
 */
import type { ReactNode } from 'react';
import type { Citation } from '../../api/client';
import { openSource } from './source';

type Find = (text: string) => { source: Citation; n: number } | null;

/** The source a word refers to: its path, its file name, or its symbol. Only an exact match counts, and only when one source has
 *  that name: with two `save` methods among the sources, a link would have to guess which one is meant. */
function finder(sources: Citation[]): Find {
  const known = new Map<string, Set<number>>();
  sources.forEach((c, i) => {
    for (const name of [c.symbol, c.symbol?.split('.').pop(), c.filename, c.filename.split('/').pop()]) if (name && name.length > 3) known.set(name, (known.get(name) ?? new Set()).add(i));
  });
  return (text) => { const at = known.get(text.replace(/\(.*\)$/, '').trim()), i = at?.size === 1 ? [...at][0] : undefined; return i === undefined ? null : { source: sources[i], n: i + 1 }; };
}

function inline(text: string, find: Find): ReactNode[] {
  return text.split(/(`[^`\n]+`|\*\*[^*\n]+\*\*)/g).map((part, i) => {
    if (part.length > 2 && part.startsWith('`') && part.endsWith('`')) {
      const code = part.slice(1, -1), hit = find(code);
      return hit ? <Reference key={i} {...hit}><code>{code}</code></Reference> : <code key={i}>{code}</code>;
    }
    if (part.length > 4 && part.startsWith('**') && part.endsWith('**')) return <strong key={i}>{inline(part.slice(2, -2), find)}</strong>;
    return part.split(/([\w./-]+\.\w{1,5}\b)/g).map((word, j) => { const hit = j % 2 ? find(word) : null; return hit ? <Reference key={`${i}-${j}`} {...hit}>{word}</Reference> : word; });
  });
}

function Reference({ source: c, n, children }: { source: Citation; n: number; children: ReactNode }) {
  return <button type="button" className="pd-ref" title={`Source ${n}: ${c.filename}`} onClick={() => openSource({ path: c.filename, start: c.line_start, end: c.line_end, label: c.symbol })}>{children}<sup>{n}</sup></button>;
}

const BULLET = /^\s*[-*•]\s+/, NUMBER = /^\s*\d+[.)]\s+/, HEADING = /^#{1,6}\s+/, FENCE = /^\s*```/;

export default function AnswerText({ text, sources = [] }: { text: string; sources?: Citation[] }) {
  const find = finder(sources);
  const lines = text.split('\n');
  const out: ReactNode[] = [];
  let i = 0;
  const take = (test: (line: string) => boolean) => { const from = i; while (i < lines.length && test(lines[i])) i += 1; return lines.slice(from, i); };
  while (i < lines.length) {
    const line = lines[i], key = i;
    if (!line.trim()) { i += 1; continue; }
    if (FENCE.test(line)) { i += 1; const code = take((l) => !FENCE.test(l)); i += 1; out.push(<pre key={key} tabIndex={0}><code>{code.join('\n')}</code></pre>); continue; }
    if (HEADING.test(line)) { i += 1; out.push(<h3 key={key}>{inline(line.replace(HEADING, ''), find)}</h3>); continue; }
    if (BULLET.test(line)) { out.push(<ul key={key}>{take((l) => BULLET.test(l)).map((l, n) => <li key={n}>{inline(l.replace(BULLET, ''), find)}</li>)}</ul>); continue; }
    if (NUMBER.test(line)) { out.push(<ol key={key} start={parseInt(line, 10)}>{take((l) => NUMBER.test(l)).map((l, n) => <li key={n}>{inline(l.replace(NUMBER, ''), find)}</li>)}</ol>); continue; }
    const paragraph = take((l) => !!l.trim() && ![FENCE, HEADING, BULLET, NUMBER].some((r) => r.test(l)));
    out.push(<p key={key}>{paragraph.flatMap((l, n) => (n ? [<br key={`b${n}`} />, ...inline(l, find)] : inline(l, find)))}</p>);
  }
  return <div className="pd-answer">{out}</div>;
}
