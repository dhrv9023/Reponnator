/**
 * architecture/KeyFiles.tsx — "Which files make this application work?" An index of files that have an evidenced role, with an
 * inspector for the selected file. The server filters, sorts and pages (GET /key-files); the inspector loads one file (GET /file).
 * Role, tier and evidence are separate columns of information; nothing here is a score.
 */
import { useEffect, useRef, useState } from 'react';
import { apiClient, type FileDetail, type KeyFile, type KeyFiles as Page } from '../api/client';
import { AskLink, CodeBlock, EvidenceIds, Resolution, Src } from './shared';

const PAGE = 60;

export default function KeyFiles({ repoKey, file, role: roleIn, onFile, onRole }: { repoKey: string; file: string | null; role: string; onFile: (path: string | null) => void; onRole: (role: string) => void }) {
  const [q, setQ] = useState('');
  const [sort, setSort] = useState<'importance' | 'path' | 'role'>('importance');
  const [everything, setEverything] = useState(false);
  const [tests, setTests] = useState(false);
  const [page, setPage] = useState<Page | null>(null);
  const [rows, setRows] = useState<KeyFile[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [detail, setDetail] = useState<FileDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const timer = useRef<number>();

  const load = (offset: number) => {
    setLoading(true);
    return apiClient.getKeyFiles(repoKey, { q, role: roleIn, sort, offset, limit: PAGE, everything, tests }).then(
      (p) => { setPage(p); setRows((r) => (offset ? [...r, ...p.files] : p.files)); setError(null); setLoading(false); },
      (e: unknown) => { setError(e instanceof Error ? e.message : 'The file index could not be loaded.'); setLoading(false); },
    );
  };
  useEffect(() => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => { void load(0); }, q ? 250 : 0);
    return () => window.clearTimeout(timer.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [repoKey, q, roleIn, sort, everything, tests]);

  // a library has few or no evidenced roles: show every application file instead of an empty list
  useEffect(() => { if (page && page.total < 5 && page.without_role > 0 && !everything && !roleIn) setEverything(true); }, [page, everything, roleIn]);

  useEffect(() => {
    if (!file) { setDetail(null); return; }
    let live = true;
    setDetail(null); setDetailError(null);
    apiClient.getArchFile(repoKey, file).then((d) => live && setDetail(d), (e: unknown) => live && setDetailError(e instanceof Error ? e.message : 'The file could not be loaded.'));
    return () => { live = false; };
  }, [repoKey, file]);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
    const i = rows.findIndex((r) => r.path === file);
    const next = rows[Math.min(rows.length - 1, Math.max(0, i + (e.key === 'ArrowDown' ? 1 : -1)))];
    if (next) { e.preventDefault(); onFile(next.path); }
  };

  return (
    <div className={`kf ${file ? 'has-file' : ''}`}>
      <div className="kf-list">
        <div className="kf-bar">
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Filter by path or reason" aria-label="Filter key files" />
          <select value={roleIn} onChange={(e) => onRole(e.target.value)} aria-label="Filter by role">
            <option value="">All roles{page ? ` (${page.total})` : ''}</option>
            {page?.facets.map((f) => <option key={f.role} value={f.role}>{f.label} ({f.count})</option>)}
          </select>
          <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Sort">
            <option value="importance">Most direct role first</option><option value="path">Path</option><option value="role">Role</option>
          </select>
          {page && page.without_role > 0 && <label className="kf-check"><input type="checkbox" checked={everything} onChange={(e) => setEverything(e.target.checked)} /> include {page.without_role} files with no evidenced role</label>}
          {page && page.test_files > 0 && <label className="kf-check"><input type="checkbox" checked={tests} onChange={(e) => setTests(e.target.checked)} /> include {page.test_files} test files</label>}
        </div>
        {error && <p className="ar-note warn" role="alert">{error}</p>}
        {page && <p className="ar-muted kf-count">{page.matched} file{page.matched === 1 ? '' : 's'}{page.test_files && !tests ? ` · ${page.test_files} test files are not listed` : ''}</p>}
        <ul className="kf-rows" role="listbox" aria-label="Key files" onKeyDown={onKey}>
          {rows.map((r, i) => {
            const head = i === 0 || rows[i - 1].tier !== r.tier;
            return (
              <li key={r.path} role="presentation">
                {head && sort === 'importance' && <p className="kf-tier">{r.tier_label}</p>}
                <button type="button" role="option" aria-selected={r.path === file} className={`kf-row ${r.path === file ? 'sel' : ''}`} onClick={() => onFile(r.path === file ? null : r.path)}>
                  <span className="mono kf-path">{r.path}</span>
                  <span className="kf-roles">{r.roles.length ? r.roles.map((x) => x.label).join(' · ') : 'No role established'}</span>
                  <span className="kf-what">{r.why || r.what}</span>
                </button>
              </li>
            );
          })}
        </ul>
        {loading && <p className="ar-muted" role="status">Loading…</p>}
        {page && rows.length < page.matched && !loading && <button type="button" className="ar-button" onClick={() => load(rows.length)}>Show {Math.min(PAGE, page.matched - rows.length)} more</button>}
        {page && !loading && page.matched === 0 && <p className="ar-muted">No file matches. {page.not_assigned}</p>}
        {page && <p className="bp-note">{page.not_assigned}</p>}
      </div>
      <aside className="kf-inspector" aria-label="File inspector">
        {!file && <div className="kf-empty"><h2>Select a file</h2><p className="ar-muted">The inspector shows why the file is listed, the source around it, what it connects to and the evidence behind each claim. Use ↑ ↓ to move through the list.</p></div>}
        {file && detailError && <p className="ar-note warn" role="alert">{detailError}</p>}
        {file && !detail && !detailError && <p className="ar-muted" role="status">Reading the file…</p>}
        {file && detail && <Inspector repoKey={repoKey} d={detail} onFile={onFile} onClose={() => onFile(null)} />}
      </aside>
    </div>
  );
}

function Inspector({ repoKey, d, onFile, onClose }: { repoKey: string; d: FileDetail; onFile: (p: string | null) => void; onClose: () => void }) {
  const r = d.row;
  return (
    <div className="kf-detail">
      <button type="button" className="ar-inline kf-close" onClick={onClose}>Close</button>
      <h2 className="mono kf-title">{d.path}</h2>
      <p className="ar-muted">{d.language} · {d.symbols_total} symbols · <Src s={d.link} label="open on GitHub" /></p>
      {r ? (
        <>
          <p className="kf-one">{r.what}</p>
          <h3>Why it matters</h3>
          {r.roles.length ? <ul className="bp-plainlist">{r.roles.map((x) => <li key={x.role}><b>{x.label}</b> <Resolution value={x.resolution} />{x.why.map((w) => <span key={w} className="kf-why">{w}</span>)}</li>)}</ul> : <p className="ar-muted">{r.why}</p>}
          {r.roles.length > 0 && <p className="ar-muted">{r.tier_label}. {r.strength}.</p>}
        </>
      ) : <p className="ar-muted">This file is not in the key-file index.</p>}
      <p className="kf-ask">
        <AskLink repoKey={repoKey} question={`Why is ${d.path} important to this application, and what does it do?`}>Ask why this file matters</AskLink>
        <AskLink repoKey={repoKey} question={`What does ${d.path} do, and which files depend on it?`}>Ask what depends on it</AskLink>
      </p>
      {d.excerpt && (<><h3>Source <small>lines {d.excerpt.first_line}–{d.excerpt.first_line + d.excerpt.lines.length - 1} of {d.excerpt.total_lines}</small></h3><CodeBlock first={d.excerpt.first_line} lines={d.excerpt.lines} />{d.excerpt.truncated && <p className="ar-muted">The file continues; open it on GitHub for the rest.</p>}</>)}
      {d.symbols.length > 0 && (<><h3>Symbols <small>{d.symbols_total}</small></h3><ul className="bp-plainlist">{d.symbols.slice(0, 14).map((s) => <li key={`${s.name}${s.source.start_line}`}><span className="mono">{s.name}</span> <span className="ar-muted">{s.kind}</span> <Src s={s.source} /></li>)}</ul></>)}
      {d.systems.length > 0 && <p><b>Works with</b> {d.systems.join(', ')}</p>}
      <Neighbours title="Uses" items={d.outgoing} onFile={onFile} />
      <Neighbours title="Used by" items={d.incoming} onFile={onFile} />
      <p className="bp-note">{d.not_a_role}</p>
      {d.evidence.length > 0 && (<><h3>Evidence <small>{d.evidence.length}</small></h3><EvidenceIds repoKey={repoKey} ids={d.evidence.map((e) => e.id)} total={d.evidence.length} /><ul className="bp-plainlist">{d.evidence.slice(0, 5).map((e) => <li key={e.id} className="ar-muted"><span className="mono">{e.rule}</span>: {e.meaning ?? e.provenance} ({e.strength})</li>)}</ul></>)}
    </div>
  );
}

function Neighbours({ title, items, onFile }: { title: string; items: FileDetail['outgoing']; onFile: (p: string) => void }) {
  if (!items.length) return null;
  return (
    <>
      <h3>{title} <small>{items.length}</small></h3>
      <ul className="bp-plainlist">{items.map((n) => (
        <li key={n.path}><button type="button" className="ar-inline mono" onClick={() => onFile(n.path)}>{n.path}</button>{' '}
          <span className="ar-muted">{Object.entries(n.types).map(([t, c]) => `${t} ×${c}`).join(', ')}{n.inferred ? ` · ${n.inferred} inferred` : ''}</span></li>
      ))}</ul>
    </>
  );
}
