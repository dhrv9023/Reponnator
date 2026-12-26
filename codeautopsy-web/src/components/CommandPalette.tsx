/**
 * CommandPalette — go to a page or another repository from the keyboard (Ctrl/Cmd+K).
 *
 * A modal dialog with one text field that controls a list: arrows move, Enter opens, Escape closes, and focus returns to
 * where it was. It lists only pages that exist and repositories this backend has stored.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { apiClient, type RepoSummary } from '../api/client';
import type { ViewMode } from './product/nav';

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectView: (view: ViewMode) => void;
  onSelectRepo: (repoKey: string) => void;
  currentRepo: string;
}

const REPO_PAGES: [ViewMode, string, string][] = [
  ['overview', 'Overview', 'What it is and where to start'],
  ['workspace', 'Ask your Codebase', 'Questions answered from the code'],
  ['architecture', 'Structure and dependency map', 'Technical view'],
  ['story', 'Detailed report', 'Technical view'],
];
const PRODUCT_PAGES: [ViewMode, string, string][] = [
  ['repos', 'Repositories', 'All repositories and their status'],
  ['academy', 'Academy', 'How CodeAutopsy works'],
  ['hero', 'Homepage', ''],
];

interface Item { id: string; label: string; hint: string; group: string; run: () => void }

export function CommandPalette(props: CommandPaletteProps) {
  return props.isOpen ? <Palette {...props} /> : null;
}

function Palette({ onClose, onSelectView, onSelectRepo, currentRepo }: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [repos, setRepos] = useState<RepoSummary[] | 'loading' | 'offline'>('loading');
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLUListElement>(null);

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    input.current?.focus();
    let live = true;
    apiClient.listRepos().then((r) => live && setRepos(r.repos), () => live && setRepos('offline'));
    return () => { live = false; if (before?.isConnected) before.focus(); };
  }, []);

  const items = useMemo(() => {
    const name = currentRepo.replace('__', '/');
    const page = (group: string) => ([view, label, hint]: [ViewMode, string, string]): Item => ({ id: view, label, hint, group, run: () => onSelectView(view) });
    const all: Item[] = [
      ...(currentRepo ? REPO_PAGES.map(page(name)) : []),
      ...(Array.isArray(repos) ? [...repos].sort((a, b) => b.ingested_at.localeCompare(a.ingested_at)).map((r): Item => ({
        id: r.repo_key, label: `${r.owner}/${r.name}`, hint: r.repo_key === currentRepo ? 'open now' : `${r.primary_language} · ${r.total_files} files`, group: 'Switch repository', run: () => onSelectRepo(r.repo_key),
      })) : []),
      ...PRODUCT_PAGES.map(page('CodeAutopsy')),
    ];
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return all.filter((i) => words.every((w) => `${i.label} ${i.hint}`.toLowerCase().includes(w)));
  }, [query, repos, currentRepo, onSelectView, onSelectRepo]);

  const at = Math.min(active, items.length - 1);
  useEffect(() => { list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' }); }, [at, items]);

  const choose = (item: Item | undefined) => { if (item) { onClose(); item.run(); } };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { e.preventDefault(); onClose(); }
    if (e.key === 'Tab') e.preventDefault();                        // the field is the only stop in the dialog
    if (e.key === 'Enter') { e.preventDefault(); choose(items[at]); }
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && items.length) { e.preventDefault(); setActive((at + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length); }
  };

  return (
    <div className="app app-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="app-palette" role="dialog" aria-modal="true" aria-label="Search pages and repositories" onKeyDown={onKey}>
        <div className="app-palette-top">
          <input ref={input} type="text" role="combobox" aria-expanded="true" aria-controls="palette-list" aria-activedescendant={items[at] ? `palette-${at}` : undefined}
            aria-label="Search pages and repositories" placeholder="Go to a page or repository" autoComplete="off" spellCheck={false}
            value={query} onChange={(e) => { setQuery(e.target.value); setActive(0); }} />
          <button type="button" className="app-tool" tabIndex={-1} onClick={onClose}>Close</button>
        </div>
        <ul id="palette-list" role="listbox" aria-label="Results" ref={list}>
          {items.map((item, i) => [
            item.group !== items[i - 1]?.group && <li key={`g-${item.group}`} role="presentation">{item.group}</li>,
            <li key={`${item.group}-${item.id}`} id={`palette-${i}`} role="option" aria-selected={i === at} onMouseMove={() => setActive(i)} onClick={() => choose(item)}><span>{item.label}</span><span>{item.hint}</span></li>,
          ])}
        </ul>
        {items.length === 0 && repos !== 'loading' && <p role="status">Nothing matches “{query}”.</p>}
        {repos === 'loading' && <p role="status">Loading repositories…</p>}
        {repos === 'offline' && <p role="status">Repositories cannot be listed: the backend does not answer.</p>}
      </div>
    </div>
  );
}
