/**
 * architecture/ArchitectureApp.tsx — the architecture workspace: four views of one repository.
 *
 * State lives in `query` (which view, what is expanded, entry point, layer) and goes to the server, which returns the finished
 * nodes and arrows. View, entry point and layer are mirrored into the URL (`arch`, `entry`, `layer`) so that a view can be
 * shared and the back button works. Filters and selection stay in the browser. A link may also name a node to select and
 * what to expand to make it visible (`node`, `expanded`, repeated); the story page uses this to open a claim's entity.
 *
 * If the backend has no valid blueprint this screen says so and offers to rebuild it. It never falls back to the older
 * call-graph diagram.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ApiError, apiClient } from '../api/client';
import { useJobPoller } from '../hooks/useJobPoller';
import Canvas, { type CanvasHandle } from './Canvas';
import { VIEWS } from './constants';
import DetailsPanel from './DetailsPanel';
import { filterEdge, layoutView } from './layout';
import Rail, { type Filters } from './Rail';
import SearchBox from './SearchBox';
import KeyFiles from './KeyFiles';
import Overview from './Overview';
import type { ArchitectureView, Layer, SearchHit, Selection, ViewEdge, ViewName, ViewNode, ViewQuery } from './types';
import './architecture.css';

/** The four screens. Overview is the default; the older diagrams live in the Dependency Explorer (components, context, deployment) and in Application Flow (flow). */
type Tab = 'overview' | 'flow' | 'files' | 'explorer';
const TABS: { id: Tab; label: string; question: string }[] = [
  { id: 'overview', label: 'Overview', question: 'How is this repository built?' },
  { id: 'flow', label: 'Application Flow', question: 'How does the application work?' },
  { id: 'files', label: 'Key Files', question: 'Which files make the application work?' },
  { id: 'explorer', label: 'Dependency Explorer', question: 'Detailed structure: components, files, symbols, systems, deployment' },
];
const EXPLORER_VIEWS = VIEWS.filter((v) => v.id !== 'flow');

function tabFromUrl(): Tab {
  const p = new URLSearchParams(window.location.search);
  const arch = p.get('arch');
  if (arch === 'files' || arch === 'overview' || arch === 'flow') return arch;
  if (arch === 'components' || arch === 'context' || arch === 'deployment' || p.get('node') || p.get('edge')) return 'explorer';
  return 'overview';
}
const fileFromUrl = () => new URLSearchParams(window.location.search).get('file');
const roleFromUrl = () => new URLSearchParams(window.location.search).get('role') ?? '';

function writeTab(tab: Tab, repoKey: string, file: string | null = null, role = '') {
  const p = new URLSearchParams({ view: 'architecture', repo: repoKey, arch: tab });
  if (tab === 'files' && file) p.set('file', file);
  if (tab === 'files' && role) p.set('role', role);
  const url = `${window.location.pathname}?${p}`;
  if (url !== window.location.pathname + window.location.search) window.history.pushState({ view: 'architecture', repo: repoKey }, '', url);
}

const NO_FILTERS: Filters = { hidden: new Set(), established: true, inferred: true };

function readUrl(): ViewQuery {
  const p = new URLSearchParams(window.location.search);
  const view = VIEWS.find((v) => v.id === p.get('arch'))?.id ?? 'components';
  const layer = p.get('layer');
  const expanded = p.getAll('expanded').filter(Boolean);
  return { view, expanded: expanded.length ? expanded.sort() : null, entry: view === 'flow' ? p.get('entry') : null, layer: view === 'deployment' && (layer === 'runtime' || layer === 'automation') ? layer : null };
}

/** The node or relationship a link asks to select, if any. */
function urlSelection(): Selection {
  const p = new URLSearchParams(window.location.search);
  const node = p.get('node'), edge = p.get('edge');
  return node ? { kind: 'node', id: node } : edge ? { kind: 'edge', id: edge } : null;
}

function writeUrl(q: ViewQuery, repoKey: string) {
  const p = new URLSearchParams({ view: 'architecture', repo: repoKey, arch: q.view });
  if (q.entry) p.set('entry', q.entry);
  if (q.layer) p.set('layer', q.layer);
  const url = `${window.location.pathname}?${p}`;
  if (url !== window.location.pathname + window.location.search) window.history.pushState({ view: 'architecture', repo: repoKey }, '', url);
}

type Problem = { kind: 'missing' | 'rebuild' | 'offline' | 'other'; message: string };

export default function ArchitectureApp({ repoKey }: { repoKey: string }) {
  const [query, setQuery] = useState<ViewQuery>(readUrl);
  const [view, setView] = useState<ArchitectureView | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [loading, setLoading] = useState(true);
  const [selection, setSelection] = useState<Selection>(urlSelection);
  const [found, setFound] = useState<SearchHit | null>(null);
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [anchor, setAnchor] = useState<string | null>(null);
  const [railOpen, setRailOpen] = useState(false);
  const [reload, setReload] = useState(0);
  const [tab, setTab] = useState<Tab>(tabFromUrl);
  const [file, setFile] = useState<string | null>(fileFromUrl);
  const [role, setRole] = useState(roleFromUrl);
  const canvas = useRef<CanvasHandle>(null);
  const reveal = useRef<string | null>(new URLSearchParams(window.location.search).get('node'));

  useEffect(() => {
    if (tab === 'overview' || tab === 'files') { setLoading(false); return; }      // the diagram is loaded only when a diagram screen is open
    let live = true;
    setLoading(true);
    apiClient.getArchitecture(repoKey, query).then(
      (v) => { if (live) { setView(v); setProblem(null); setLoading(false); } },
      (e: unknown) => {
        if (!live) return;
        const status = e instanceof ApiError ? e.status : 0;
        const message = e instanceof Error ? e.message : 'Unknown error';
        // an entry point from an old link may be gone: show the default instead of an error
        if (status === 404 && query.entry) { setQuery({ ...query, entry: null }); return; }
        setView(null);
        setLoading(false);
        setProblem({ kind: status === 0 ? 'offline' : status === 404 ? 'missing' : status === 409 ? 'rebuild' : 'other', message });
      },
    );
    return () => { live = false; };
  }, [repoKey, query, reload, tab]);

  useEffect(() => {
    const back = () => { const s = urlSelection(); reveal.current = s?.kind === 'node' ? s.id : null; setSelection(s); setQuery(readUrl()); setTab(tabFromUrl()); setFile(fileFromUrl()); setRole(roleFromUrl()); };
    window.addEventListener('popstate', back);
    return () => window.removeEventListener('popstate', back);
  }, []);

  const go = useCallback((q: ViewQuery, select: Selection = null) => {
    setTab(q.view === 'flow' ? 'flow' : 'explorer');
    writeUrl(q, repoKey);
    setSelection(select);
    setFound(null);
    setAnchor(null);
    setFilters(NO_FILTERS);
    setQuery(q);
    setRailOpen(false);
  }, [repoKey]);

  const openTab = (t: Tab, f: string | null = null, r = '') => {
    if (t === 'flow') { go({ view: 'flow', expanded: null, entry: null, layer: null }); return; }
    if (t === 'explorer') { go({ view: query.view === 'flow' ? 'components' : query.view, expanded: null, entry: null, layer: null }); return; }
    setTab(t); setFile(f); setRole(r); setSelection(null);
    writeTab(t, repoKey, f, r);
  };

  const toggle = useCallback((n: ViewNode) => {
    if (!view) return;
    const open = new Set(view.expanded);
    if (open.has(n.id)) open.delete(n.id); else open.add(n.id);
    setAnchor(n.id);
    setQuery({ ...query, entry: view.entry ?? query.entry, expanded: [...open].sort() });
  }, [view, query]);

  const pick = (h: SearchHit) => {
    const open = h.view === view?.meta.view ? new Set([...view.expanded, ...h.expanded]) : new Set(h.expanded);
    reveal.current = h.node;
    go({ view: h.view, expanded: open.size ? [...open].sort() : null, entry: h.entry ?? null, layer: null }, { kind: 'node', id: h.node });
    setFound(h);
  };

  const layout = useMemo(() => (view ? layoutView(view) : null), [view]);
  const edges = useMemo(() => (view ? view.edges.map((e) => filterEdge(e, filters.hidden, filters.established, filters.inferred)).filter((e): e is ViewEdge => e !== null) : []), [view, filters]);

  // after a search hit has been drawn, bring it to the middle
  useEffect(() => {
    if (view && reveal.current && view.nodes.some((n) => n.id === reveal.current)) { const id = reveal.current; reveal.current = null; requestAnimationFrame(() => canvas.current?.centre(id)); }
  }, [view, layout]);

  const tabs = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = tabs.current?.querySelector<HTMLElement>('[aria-selected="true"]'); if (t && tabs.current) tabs.current.scrollLeft = t.offsetLeft - 24; }, [tab]);      // narrow screens scroll the tabs

  const snap = tab === 'flow' || tab === 'explorer' ? view?.meta.snapshot : undefined;
  return (
    <div className="ar-root">
      <header className="ar-top">
        <div className="ar-tabs" ref={tabs} role="tablist" aria-label="Architecture views">
          {TABS.map((t) => <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} title={t.question} onClick={() => openTab(t.id)}>{t.label}</button>)}
        </div>
        <SearchBox repoKey={repoKey} onPick={pick} />
        {snap && view && (
          <p className="ar-commit">commit{' '}
            {snap.pinned && snap.commit_sha ? <a className="mono" href={`${snap.url}/tree/${snap.commit_sha}`} target="_blank" rel="noopener noreferrer" title={`Analysed at commit ${snap.commit_sha}`}>{snap.commit_sha.slice(0, 10)}</a> : <span className="ar-unpinned">commit not recorded</span>}
          </p>
        )}
      </header>
      {tab === 'explorer' && (
        <Headline title="Dependency Explorer" lead="Everything the analysis can draw." method={view?.meta.statement}>
          <div className="ar-switch" role="tablist" aria-label="Explorer views">
            {EXPLORER_VIEWS.map((v) => <button key={v.id} type="button" role="tab" aria-selected={query.view === v.id} title={v.question} onClick={() => go({ view: v.id, expanded: null, entry: null, layer: null })}>{v.label}</button>)}
          </div>
        </Headline>
      )}
      {tab === 'flow' && <Headline title="Application Flow" lead="What the code can reach from one entry point, not the order in which it runs."
        method="Arrows are static relationships found in the source. Established arrows follow from the code by a fixed rule; inferred ones come from a heuristic and can be wrong. Where evidence stops, the flow stops." />}
      {tab === 'files' && <Headline title="Key Files" lead="Files with a specific, evidenced role. Size and number of connections play no part." />}
      {snap?.warning && <p className="ar-banner">{snap.warning}</p>}
      {view && view.meta.blueprint_status === 'partial' && <p className="ar-banner">The analysis of this repository is incomplete, so parts can be missing here. Reasons are listed in the details.</p>}

      {tab === 'overview' ? <Overview repoKey={repoKey} onOpen={(t, f, r) => openTab(t, f ?? null, r ?? '')} />
        : tab === 'files' ? <KeyFiles repoKey={repoKey} file={file} role={role} onFile={(f) => { setFile(f); writeTab('files', repoKey, f, role); }} onRole={(r) => { setRole(r); writeTab('files', repoKey, file, r); }} />
        : problem ? <ProblemScreen problem={problem} repoKey={repoKey} onRetry={() => setReload((n) => n + 1)} /> : (
        <div className={`ar-body ${railOpen ? 'rail-open' : ''}`}>
          {view && <Rail view={view} filters={filters} shown={edges.length} onFilters={setFilters} onEntry={(entry) => go({ view: 'flow', entry, expanded: null })} onLayer={(layer: Layer) => go({ view: 'deployment', layer })} />}
          <div className="ar-stage" aria-busy={loading}>
            {view && layout && (view.nodes.length ? (
              <Canvas ref={canvas} nodes={view.nodes} edges={edges} layout={layout} selection={selection} anchor={anchor} fitKey={`${view.meta.blueprint_hash}:${view.meta.view}:${view.entry}:${view.layer}`} onSelect={(s) => { setSelection(s); setFound(null); }} onToggle={toggle} />
            ) : <div className="ar-empty"><h2>Nothing to draw</h2><p>{view.meta.warnings[0] ?? 'The analysis found nothing for this view.'}</p></div>)}
            {loading && <p className="ar-loading" role="status">{view ? 'Updating' : 'Loading the architecture'}</p>}
            <div className="ar-tools">
              <button type="button" className="ar-rail-button" aria-expanded={railOpen} onClick={() => setRailOpen(!railOpen)}>Filters and legend</button>
              <button type="button" onClick={() => canvas.current?.zoom(1.25)} aria-label="Zoom in">+</button>
              <button type="button" onClick={() => canvas.current?.zoom(0.8)} aria-label="Zoom out">−</button>
              <button type="button" onClick={() => canvas.current?.fit()}>Fit</button>
              <button type="button" onClick={() => { go({ view: query.view, expanded: null, entry: view?.entry ?? null, layer: view?.layer ?? null }); canvas.current?.fit(); }}>Reset</button>
            </div>
          </div>
          {view && <DetailsPanel repoKey={repoKey} view={view} query={{ view: view.meta.view, expanded: view.expanded.length ? view.expanded : null, entry: view.entry, layer: view.layer }} edges={edges} selection={selection} found={found} onSelect={(s) => { setSelection(s); if (s?.kind === 'node') canvas.current?.centre(s.id); }} onToggle={toggle} onOpenFlow={(entry) => go({ view: 'flow' as ViewName, entry, expanded: null })} />}
        </div>
      )}
    </div>
  );
}

/** Title of a screen, one line on what it shows, and the method behind it on request. */
function Headline({ title, lead, method, children }: { title: string; lead: string; method?: string; children?: React.ReactNode }) {
  return (
    <div className="ar-headline">
      <h1>{title}</h1>
      {children}
      <p>{lead}</p>
      {method && <details><summary>How to read this</summary><p>{method}</p></details>}
    </div>
  );
}

function ProblemScreen({ problem, repoKey, onRetry }: { problem: Problem; repoKey: string; onRetry: () => void }) {
  const { pollJobStatus, stopPolling } = useJobPoller();
  const [step, setStep] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => stopPolling, [stopPolling]);
  const rebuild = async () => {
    setFailed(null);
    setStep('Starting');
    try {
      const job = await apiClient.parseRepo(repoKey);
      await pollJobStatus(job.job_id, 'parse', setStep, () => undefined);
      onRetry();
    } catch (e) { setFailed(e instanceof Error ? e.message : 'The analysis failed.'); } finally { setStep(null); }
  };
  const title = { missing: 'This repository has not been analysed', rebuild: 'The architecture has to be rebuilt', offline: 'The backend does not answer', other: 'The architecture could not be loaded' }[problem.kind];
  return (
    <div className="ar-empty" role="alert">
      <h2>{title}</h2>
      <p>{problem.kind === 'offline' ? 'Start it, then try again.' : problem.message}</p>
      {problem.kind === 'offline' && <pre>cd codeautopsy{'\n'}python -m uvicorn api.main:app --port 8000</pre>}
      {failed && <p className="ar-note warn">{failed}</p>}
      {problem.kind === 'rebuild' ? <button type="button" className="ar-button" disabled={step !== null} onClick={rebuild}>{step ?? 'Rebuild the analysis'}</button> : <button type="button" className="ar-button" onClick={onRetry}>Try again</button>}
    </div>
  );
}
