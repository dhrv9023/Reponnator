/**
 * architecture/Rail.tsx — left column: entry points (request flow), layer (deployment), filters and the legend.
 * The legend lists only what the current view contains.
 */
import { useMemo, useState } from 'react';
import { CATEGORY, ENTRY_TYPE, RELATION, STATE } from './constants';
import type { ArchitectureView, Category, Layer, Resolution } from './types';

export interface Filters { hidden: ReadonlySet<string>; established: boolean; inferred: boolean }

interface Props {
  view: ArchitectureView;
  filters: Filters;
  shown: number;
  onFilters: (f: Filters) => void;
  onEntry: (id: string) => void;
  onLayer: (l: Layer) => void;
}

export default function Rail({ view, filters, shown, onFilters, onEntry, onLayer }: Props) {
  const types = useMemo(() => {
    const count = new Map<string, number>();
    for (const e of view.edges) for (const p of e.parts) count.set(p.type, (count.get(p.type) ?? 0) + p.count);
    return [...count].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? -1 : 1));
  }, [view]);
  const states = new Set<Resolution>(view.edges.map((e) => e.resolution));
  const categories = [...new Set(view.nodes.map((n) => n.category))].sort((a, b) => order(a) - order(b));
  const toggleType = (t: string) => { const hidden = new Set(filters.hidden); if (hidden.has(t)) hidden.delete(t); else hidden.add(t); onFilters({ ...filters, hidden }); };
  const off = view.edges.length - shown;
  return (
    <nav className="ar-rail" aria-label="Filters and legend">
      {view.meta.view === 'flow' && view.entries.length > 0 && <Entries view={view} onEntry={onEntry} />}
      {view.meta.view === 'deployment' && view.layers.length > 1 && (
        <section><h3>Layer</h3><div className="ar-segment">{view.layers.map((l) => <button key={l} type="button" aria-pressed={view.layer === l} onClick={() => onLayer(l)}>{l === 'runtime' ? 'Runtime' : 'Automation'}</button>)}</div></section>
      )}
      {types.length > 0 && (
        <section>
          <h3>Relationships</h3>
          {types.map(([t, n]) => <label key={t} className="ar-check"><input type="checkbox" checked={!filters.hidden.has(t)} onChange={() => toggleType(t)} />{RELATION[t] ?? t}<span>{n}</span></label>)}
          <h3>Certainty</h3>
          <label className="ar-check"><input type="checkbox" checked={filters.established} onChange={() => onFilters({ ...filters, established: !filters.established })} />Established</label>
          <label className="ar-check"><input type="checkbox" checked={filters.inferred} onChange={() => onFilters({ ...filters, inferred: !filters.inferred })} />Inferred</label>
          {off > 0 && <p className="ar-muted">{off} of {view.edges.length} arrows hidden by filters. <button type="button" className="ar-inline" onClick={() => onFilters({ hidden: new Set(), established: true, inferred: true })}>Show all</button></p>}
        </section>
      )}
      <section className="ar-legend">
        <h3>Legend</h3>
        {(['established', 'mixed', 'inferred'] as const).filter((s) => states.has(s)).map((s) => (
          <p key={s} title={STATE[s].text}><svg width="34" height="8" aria-hidden="true"><path className={`ar-key ${s}`} d="M0 4H34" /></svg>{STATE[s].label}</p>
        ))}
        {categories.map((c) => <p key={c}><i className={`ar-swatch c-${c}`} />{CATEGORY[c]}</p>)}
        <p className="ar-muted">Ambiguous and unresolved references are listed in the details, never drawn.</p>
      </section>
    </nav>
  );
}

const ORDER = Object.keys(CATEGORY) as Category[];
const order = (c: Category) => ORDER.indexOf(c);

function Entries({ view, onEntry }: { view: ArchitectureView; onEntry: (id: string) => void }) {
  const [q, setQ] = useState('');
  const [weak, setWeak] = useState(false);
  const match = view.entries.filter((e) => `${e.label} ${e.file}`.toLowerCase().includes(q.trim().toLowerCase()));
  const candidates = match.filter((e) => !e.verified);
  const list = match.filter((e) => e.verified || weak || e.id === view.entry);
  const groups = [...new Set(list.map((e) => e.type))];
  return (
    <section>
      <h3>Entry point</h3>
      {view.entries.length > 8 && <input className="ar-filter" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter" aria-label="Filter entry points" />}
      <div className="ar-entries">
        {groups.map((g) => (
          <div key={g}><h4>{ENTRY_TYPE[g] ?? g}</h4>{list.filter((e) => e.type === g).map((e) => (
            <button key={e.id} type="button" aria-pressed={e.id === view.entry} title={e.file} onClick={() => onEntry(e.id)}><span className="mono">{e.label}</span><small>{[!e.verified && 'candidate', e.reaches ? `reaches ${e.reaches} system${e.reaches > 1 ? 's' : ''}` : e.functions ? `${e.functions} function${e.functions > 1 ? 's' : ''}` : ''].filter(Boolean).join(' · ')}</small></button>
          ))}</div>
        ))}
        {list.length === 0 && <p className="ar-muted">No verified entry point matches.</p>}
      </div>
      {candidates.length > 0 && <label className="ar-check"><input type="checkbox" checked={weak} onChange={() => setWeak(!weak)} />Show candidates<span>{candidates.length}</span></label>}
    </section>
  );
}
