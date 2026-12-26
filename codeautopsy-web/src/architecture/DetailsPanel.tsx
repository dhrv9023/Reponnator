/**
 * architecture/DetailsPanel.tsx — the evidence side of the diagram.
 *
 * With a selection: what the node or arrow is, what it is connected to, and every piece of evidence for it, down to the source
 * lines. Without one: what this view claims, what it leaves out, and what the analysis could not establish.
 */
import { navigate } from '../components/product/nav';
import { useEffect, useState } from 'react';
import { apiClient } from '../api/client';
import { place, RELATION, STATE } from './constants';
import type { ArchitectureView, Evidence, Excerpt, SearchHit, Selection, SourceLink, Uncertainty, ViewEdge, ViewNode, ViewQuery } from './types';

interface Props {
  repoKey: string;
  view: ArchitectureView;
  query: ViewQuery;
  edges: ViewEdge[];
  selection: Selection;
  /** Symbol found by search; its file is the selected node. */
  found: SearchHit | null;
  onSelect: (s: Selection) => void;
  onToggle: (n: ViewNode) => void;
  onOpenFlow: (entry: string) => void;
}

export default function DetailsPanel(props: Props) {
  const { view, selection, onSelect } = props;
  const node = selection?.kind === 'node' ? view.nodes.find((n) => n.id === selection.id) : undefined;
  const edge = selection?.kind === 'edge' ? props.edges.find((e) => e.id === selection.id) : undefined;
  return (
    <aside className={`ar-details ${node || edge ? 'open' : ''}`} aria-label="Details">
      {(node || edge) && <button type="button" className="ar-close" onClick={() => onSelect(null)} aria-label="Close details">Close</button>}
      {node ? <NodeDetails key={node.id} node={node} {...props} /> : edge ? <EdgeDetails key={edge.id} edge={edge} {...props} /> : <Overview {...props} />}
    </aside>
  );
}

// ---------------------------------------------------------------------------

function Overview({ view, onSelect }: Props) {
  const m = view.meta;
  return (
    <>
      <h2>{m.title}</h2>
      <p className="ar-muted">{m.node_count} nodes, {m.edge_count} arrows. Select one to see the evidence behind it.</p>
      {m.warnings.map((w) => <p key={w} className="ar-note warn">{w}</p>)}
      {m.omitted.length > 0 && <Section title="Not drawn">{m.omitted.map((o) => <p key={o} className="ar-note">{o}</p>)}</Section>}
      <Uncertainties items={view.uncertainties} total={view.uncertainties_total} onSelect={onSelect} />
      <Section title="Analysed version">
        <dl className="ar-facts">
          <dt>Commit</dt><dd className="mono">{m.snapshot.commit_sha ?? 'not recorded'}</dd>
          <dt>Blueprint</dt><dd className="mono">{m.blueprint_hash.slice(0, 12)} · schema {m.blueprint_schema} · {m.blueprint_status}</dd>
        </dl>
      </Section>
    </>
  );
}

/** The question that "Ask about this" sends: it names the selected thing and what kind of thing it is, so retrieval has something to find. */
function askAbout(n: ViewNode): string {
  switch (n.category) {
    case 'entry': case 'interface': return `What happens when ${n.label} is called or started? Which files implement it?`;
    case 'data': return `How does the code use ${n.label}? Which files read or write to it?`;
    case 'external': case 'unknown_destination': case 'internal_endpoint': return `Where does the code send requests to ${n.label}, and what for?`;
    case 'messaging': return `How is ${n.label} used for queues or background work?`;
    case 'infrastructure': case 'automation': return `What does ${n.label} configure, and which files does it refer to?`;
    default: return `What does ${n.label} do, and what depends on it?`;
  }
}

function NodeDetails({ node: n, view, edges, onSelect, onToggle, onOpenFlow, found, repoKey, query }: Props & { node: ViewNode }) {
  const name = new Map(view.nodes.map((x) => [x.id, x.label]));
  const incoming = edges.filter((e) => e.target === n.id), outgoing = edges.filter((e) => e.source === n.id);
  const mine = view.uncertainties.filter((u) => u.node === n.id);
  const entries = (n.attributes.entry_ids ?? []).map((id, i) => ({ id, label: n.contains[i] }));
  return (
    <>
      <p className="ar-kind">{n.kind}</p>
      <h2 className="ar-name">{n.label}</h2>
      {found?.symbol && found.node === n.id && <p className="ar-found">Contains <b className="mono">{found.label}</b> <span>{found.kind}, {found.where}</span></p>}
      <p className="ar-strength"><b>{n.strength}</b>{n.resolution === 'inferred' && ': the classification is inferred'}</p>
      {n.expandable && <button type="button" className="ar-button" onClick={() => onToggle(n)}>{n.is_group ? 'Collapse' : n.category === 'symbol' ? 'Show its other calls' : 'Expand'}</button>}
      <button type="button" className="ar-inline" onClick={() => navigate({ view: 'workspace', repo: repoKey, q: askAbout(n) })}>Ask about this</button>
      {n.description && <blockquote className="ar-quote">{n.description}<cite>Quoted from the package docstring</cite></blockquote>}
      {n.warnings.map((w) => <p key={w} className="ar-note warn">{w}</p>)}
      <dl className="ar-facts">{n.facts.map((f) => <div key={f.label}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}</dl>
      {entries.length > 0 && <Section title="Entry points" count={entries.length}><ul className="ar-links">{entries.map((e) => <li key={e.id}><button type="button" onClick={() => onOpenFlow(e.id)}>{e.label}<span>open flow</span></button></li>)}</ul></Section>}
      <Uncertainties items={mine} total={mine.length} onSelect={onSelect} />
      <Relations title="Outgoing" items={outgoing} other={(e) => name.get(e.target)} onSelect={onSelect} />
      <Relations title="Incoming" items={incoming} other={(e) => name.get(e.source)} onSelect={onSelect} />
      {n.symbols.length > 0 && (
        <Section title="Symbols" count={n.symbols_total} hint="most connected first">
          <ul className="ar-symbols">{n.symbols.map((s) => <li key={s.id} className={s.id === found?.symbol ? 'focus' : ''}><span className="mono">{s.name}</span><em>{s.kind}</em><Place source={s.source} /></li>)}</ul>
          {n.symbols_total > n.symbols.length && <p className="ar-muted">{n.symbols_total - n.symbols.length} more. Use search to find one.</p>}
        </Section>
      )}
      {entries.length === 0 && n.contains.length > 0 && <Section title={n.category === 'symbol' ? 'Calls not drawn' : 'Contains'} count={n.contains.length}><ul className="ar-plain">{n.contains.map((c, i) => <li key={`${c}-${i}`} className="mono">{c}</li>)}</ul></Section>}
      {n.sources.length > 0 && <Section title="Source" count={n.sources_total}><ul className="ar-plain">{n.sources.map((s) => <li key={place(s)}><Place source={s} /></li>)}</ul>{n.sources_total > n.sources.length && <p className="ar-muted">{n.sources_total - n.sources.length} more</p>}</Section>}
      <EvidenceList repoKey={repoKey} query={query} item={n.id} ids={n.evidence_ids} total={n.evidence_total} known={view.evidence} />
    </>
  );
}

function EdgeDetails({ edge: e, view, onSelect, repoKey, query }: Props & { edge: ViewEdge }) {
  const end = (id: string) => view.nodes.find((n) => n.id === id);
  const s = end(e.source), t = end(e.target);
  return (
    <>
      <p className="ar-kind">Relationship</p>
      <h2 className="ar-name">{s?.label} <span className="ar-arrow" aria-label="to">→</span> {t?.label}</h2>
      <p className="ar-strength"><b>{STATE[e.resolution].label}</b> · {e.strength}</p>
      <p className="ar-muted">{STATE[e.resolution].text}</p>
      {e.line && <p className="ar-muted">The first call is written on line {e.line} of the calling function&apos;s file. That is its place in the text, not a guarantee of when or whether it runs.</p>}
      <Section title="Made of">
        <ul className="ar-parts">{e.parts.map((p) => (
          <li key={`${p.type}-${p.resolution}-${p.rule}`}><span className={`ar-state ${p.resolution}`} /><div><b>{RELATION[p.type] ?? p.type}</b>{p.count > 1 && ` ×${p.count}`} <em>{p.resolution}</em><p>Why: {p.meaning}</p></div></li>
        ))}</ul>
      </Section>
      <Section title="Ends">
        <ul className="ar-links">{[s, t].map((n, i) => n && <li key={i}><button type="button" onClick={() => onSelect({ kind: 'node', id: n.id })}>{n.label}<span>{i ? 'target' : 'source'}, {n.kind}</span></button></li>)}</ul>
      </Section>
      <EvidenceList repoKey={repoKey} query={query} item={e.id} ids={e.evidence_ids} total={e.evidence_total} known={view.evidence} />
      {e.relationships_total > 0 && <p className="ar-muted">{e.relationships_total} blueprint relationship{e.relationships_total > 1 && 's'}: <span className="mono">{e.relationship_ids.slice(0, 3).join(', ')}{e.relationships_total > 3 && ' …'}</span></p>}
    </>
  );
}

// ---------------------------------------------------------------------------

function Relations({ title, items, other, onSelect }: { title: string; items: ViewEdge[]; other: (e: ViewEdge) => string | undefined; onSelect: (s: Selection) => void }) {
  if (!items.length) return null;
  return <Section title={title} count={items.length}><ul className="ar-links">{items.map((e) => <li key={e.id}><button type="button" onClick={() => onSelect({ kind: 'edge', id: e.id })}><i className={`ar-state ${e.resolution}`} />{other(e)}<span>{e.label}</span></button></li>)}</ul></Section>;
}

const KIND = { ambiguous: 'Ambiguous', unresolved: 'Unresolved', unknown: 'Unknown', library: 'Library' };

function Uncertainties({ items, total, onSelect }: { items: Uncertainty[]; total: number; onSelect: (s: Selection) => void }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  const shown = all ? items : items.slice(0, 6);
  return (
    <Section title="Not established" count={total} hint="not drawn as arrows">
      <ul className="ar-uncertain">{shown.map((u, i) => (
        <li key={`${u.title}-${i}`}>
          <b>{u.title}</b><em>{KIND[u.kind]}</em>
          <p>{u.detail}</p>
          {u.candidates.length > 0 && <ul className="ar-plain">{u.candidates.map((c) => <li key={c.label} className="mono">{c.label}</li>)}</ul>}
          {u.sources.slice(0, 3).map((s) => <Place key={place(s)} source={s} />)}
          {u.node && <button type="button" className="ar-inline" onClick={() => onSelect({ kind: 'node', id: u.node! })}>Show in diagram</button>}
        </li>
      ))}</ul>
      {items.length > shown.length && <button type="button" className="ar-button" onClick={() => setAll(true)}>Show {items.length - shown.length} more</button>}
    </Section>
  );
}

function EvidenceList({ repoKey, query, item, ids, total, known }: { repoKey: string; query: ViewQuery; item: string; ids: string[]; total: number; known: Record<string, Evidence> }) {
  const [more, setMore] = useState<Evidence[] | null>(null);
  const [state, setState] = useState<'idle' | 'loading' | 'failed'>('idle');
  const list = more ?? ids.map((i) => known[i]).filter(Boolean);
  const load = async () => {
    setState('loading');
    try {
      const page = await apiClient.getArchitectureEvidence(repoKey, query, item, more?.length ?? 0);
      setMore([...(more ?? []), ...page.evidence]);
      setState('idle');
    } catch { setState('failed'); }
  };
  return (
    <Section title="Evidence" count={total}>
      <p className="ar-muted">Strength says what kind of evidence this is. The number behind it is an order of evidence kinds, not a probability.</p>
      <ul className="ar-evidence">{list.map((e) => <EvidenceItem key={e.id} repoKey={repoKey} e={e} />)}</ul>
      {list.length < total && <button type="button" className="ar-button" disabled={state === 'loading'} onClick={load}>{state === 'loading' ? 'Loading' : `Show ${more ? 'more' : 'all'} (${total - (more ? list.length : 0)})`}</button>}
      {state === 'failed' && <p className="ar-note warn">The evidence could not be loaded. Try again.</p>}
    </Section>
  );
}

function EvidenceItem({ repoKey, e }: { repoKey: string; e: Evidence }) {
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState<Excerpt | 'none' | null>(null);
  useEffect(() => {
    if (!open || code || !e.source) return;
    let live = true;
    apiClient.getArchitectureSource(repoKey, e.id).then((x) => live && setCode(x), () => live && setCode('none'));
    return () => { live = false; };
  }, [open, code, e, repoKey]);
  const s = e.source;
  return (
    <li>
      <div className="ar-ev-head"><span className="mono">{e.id}</span><em>{e.strength} ({e.confidence.toFixed(2)})</em></div>
      {s && <Place source={s} />}
      <p>{e.meaning ?? e.rule.replace(/_/g, ' ')}</p>
      <p className="ar-muted">{e.producer} · {e.provenance.replace(/_/g, ' ')}</p>
      {s?.start_line && <button type="button" className="ar-inline" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? 'Hide code' : 'Show code'}</button>}
      {open && code === 'none' && <p className="ar-muted">The source text of this record is not stored.</p>}
      {open && code && code !== 'none' && (
        <pre className="ar-code">{code.lines.map((line, i) => {
          const no = code.first_line + i, hit = s?.start_line && no >= s.start_line && no <= (s.end_line ?? s.start_line);
          return <div key={no} className={hit ? 'hit' : ''}><span>{no}</span>{line || ' '}</div>;
        })}{code.truncated && <div><span>…</span></div>}</pre>
      )}
    </li>
  );
}

/** File and lines: a GitHub link at the analysed commit if there is one, and a button that copies the reference. */
function Place({ source: s }: { source: SourceLink }) {
  const [copied, setCopied] = useState(false);
  const text = place(s);
  const copy = async () => { try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1200); } catch { /* no clipboard permission */ } };
  // the backend builds these links; anything that is not a GitHub blob URL is shown as text
  const safe = s.url?.startsWith('https://github.com/') ? s.url : null;
  return <span className="ar-place">{safe ? <a className="mono" href={safe} target="_blank" rel="noopener noreferrer" title="Open on GitHub at the analysed commit">{text}</a> : <span className="mono">{text}</span>}<button type="button" onClick={copy} aria-label={`Copy ${text}`}>{copied ? 'Copied' : 'Copy'}</button></span>;
}

function Section({ title, count, hint, children }: { title: string; count?: number; hint?: string; children: React.ReactNode }) {
  return <section><h3>{title}{count !== undefined && <span>{count}</span>}{hint && <small>{hint}</small>}</h3>{children}</section>;
}
