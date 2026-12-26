/** architecture/shared.tsx — small pieces used by the Overview, Key Files and Flow screens: source links, the Ask link, evidence lines. */
import { useState } from 'react';
import { apiClient, type Link } from '../api/client';
import { navigate } from '../components/product/nav';
import { placeOf } from './place';
import type { Excerpt } from './types';

/** A place in the repository: the pinned GitHub link when the snapshot is pinned, plain text otherwise. */
export function Src({ s, label }: { s: Link; label?: string }) {
  return s.url ? <a className="mono ar-src" href={s.url} target="_blank" rel="noopener noreferrer" title="Open at the analysed commit on GitHub">{label ?? placeOf(s)}</a> : <span className="mono ar-src">{label ?? placeOf(s)}</span>;
}

/** "Ask about this": opens Q&A with a question that names the selected thing. Q&A keeps its own retrieval and citation checks. */
export function AskLink({ repoKey, question, children }: { repoKey: string; question: string; children?: React.ReactNode }) {
  return <button type="button" className="ar-inline" onClick={() => navigate({ view: 'workspace', repo: repoKey, q: question })}>{children ?? 'Ask about this'}</button>;
}

/** Evidence ids behind a claim. Opening one reads the cited lines (secrets are redacted by the server). */
export function EvidenceIds({ repoKey, ids, total }: { repoKey: string; ids: string[]; total: number }) {
  const [open, setOpen] = useState<string | null>(null);
  const [code, setCode] = useState<Excerpt | 'none' | null>(null);
  const show = (id: string) => {
    if (open === id) { setOpen(null); return; }
    setOpen(id); setCode(null);
    apiClient.getArchitectureSource(repoKey, id).then(setCode, () => setCode('none'));
  };
  if (!ids.length) return <p className="ar-muted">No evidence ids: this comes from counting files.</p>;
  return (
    <div className="ar-evids">
      <p className="ar-muted">Evidence ({total}){total > ids.length ? `, first ${ids.length}` : ''}: {ids.map((id) => <button key={id} type="button" className="mono ar-evid" aria-pressed={open === id} onClick={() => show(id)}>{id.slice(0, 11)}</button>)}</p>
      {open && (code === null ? <p className="ar-muted" role="status">Reading the source…</p> : code === 'none' ? <p className="ar-muted">The source text of this evidence is not stored.</p> : <CodeBlock first={code.first_line} lines={code.lines} />)}
    </div>
  );
}

export function CodeBlock({ first, lines, mark }: { first: number; lines: string[]; mark?: number }) {
  return <pre className="ar-code" tabIndex={0}>{lines.map((l, i) => <span key={i} className={first + i === mark ? 'hit' : ''}><i>{first + i}</i>{l}{'\n'}</span>)}</pre>;
}

export function Resolution({ value }: { value: string }) {
  return <span className={`ar-res ${value}`} title={value === 'established' ? 'Follows from the code or a configuration file by a fixed rule.' : 'A documented heuristic suggests this; it can be wrong.'}>{value === 'established' ? 'established' : 'inferred'}</span>;
}
