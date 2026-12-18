/**
 * architecture/SearchBox.tsx — finds components, files, symbols, entry points and systems on the server, so that things which are
 * collapsed right now are found too. Picking a hit opens what is needed to show it.
 */
import { useEffect, useRef, useState } from 'react';
import { apiClient } from '../api/client';
import type { SearchHit } from './types';

export default function SearchBox({ repoKey, onPick }: { repoKey: string; onPick: (h: SearchHit) => void }) {
  const [q, setQ] = useState('');
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!q.trim()) { setHits(null); return; }
    let live = true;
    const timer = setTimeout(() => {
      apiClient.searchArchitecture(repoKey, q).then((r) => { if (live) { setHits(r.hits); setActive(0); } }, () => live && setHits([]));
    }, 180);
    return () => { live = false; clearTimeout(timer); };
  }, [q, repoKey]);

  const pick = (h: SearchHit) => { setQ(''); setHits(null); input.current?.blur(); onPick(h); };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { setQ(''); setHits(null); }
    if (!hits?.length) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setActive((a) => (a + (e.key === 'ArrowDown' ? 1 : hits.length - 1)) % hits.length); }
    if (e.key === 'Enter') pick(hits[active]);
  };
  return (
    <div className="ar-search">
      <input ref={input} type="search" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder="Find a component, symbol or service" aria-label="Search the architecture" role="combobox" aria-expanded={!!hits} aria-controls="ar-hits" autoComplete="off" spellCheck={false} />
      {hits && (
        <ul id="ar-hits" role="listbox">
          {hits.length === 0 && <li className="none">Nothing in this repository matches.</li>}
          {hits.map((h, i) => (
            <li key={`${h.node}-${h.symbol ?? i}`} role="option" aria-selected={i === active}>
              <button type="button" tabIndex={-1} onMouseEnter={() => setActive(i)} onMouseDown={(e) => e.preventDefault()} onClick={() => pick(h)}><b>{h.label}</b><em>{h.kind}</em>{h.where && <span className="mono">{h.where}</span>}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
