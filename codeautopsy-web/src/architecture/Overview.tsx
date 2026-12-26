/**
 * architecture/Overview.tsx — "How is this repository built?" An editorial page assembled from one request (GET /overview).
 * Nothing here is written by a model: technologies, structure, core files and observations all come from the RepoBlueprint, and
 * each carries the evidence ids behind it. Declared, imported, initialized and used are shown as different findings.
 */
import { Fragment, useEffect, useState } from 'react';
import { ApiError, apiClient, type ArchOverview, type StructureNode, type Technology } from '../api/client';
import { AskLink, EvidenceIds, Resolution, Src } from './shared';

export interface OverviewProps { repoKey: string; onOpen: (tab: 'overview' | 'flow' | 'files' | 'explorer', file?: string, role?: string) => void }

export default function Overview({ repoKey, onOpen }: OverviewProps) {
  const [data, setData] = useState<ArchOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    setData(null); setError(null);
    apiClient.getArchOverview(repoKey).then((d) => live && setData(d), (e: unknown) => live && setError(e instanceof ApiError && e.status === 409 ? e.message : e instanceof Error ? e.message : 'The overview could not be loaded.'));
    return () => { live = false; };
  }, [repoKey]);
  if (error) return <div className="ar-empty" role="alert"><h2>The overview is not available</h2><p>{error}</p></div>;
  if (!data) return <div className="ar-empty"><p role="status">Reading the analysis…</p></div>;
  const { intro, technologies, structure, core_files, observations } = data;
  return (
    <div className="bp-page">
      <header className="bp-head">
        <h1>How {intro.repo} is built</h1>
        <p className="bp-meta">
          {intro.pinned && intro.commit_sha ? <>commit <a className="mono" href={`${intro.url}/tree/${intro.commit_sha}`} target="_blank" rel="noopener noreferrer">{intro.commit_sha.slice(0, 10)}</a></> : 'commit not recorded'}
          {' · '}analysis {intro.status}{' · '}{intro.counts.symbols} symbols read{' · '}{intro.counts.application_source} application source files
        </p>
        {intro.readme && <blockquote className="bp-readme">“{intro.readme.text}”<cite>First paragraph of the README, quoted · <Src s={intro.readme.source} label="README" /></cite></blockquote>}
        <p className="bp-lede">{intro.summary}</p>
        <p className="bp-note">{intro.summary_note}</p>
        {intro.status === 'partial' && <p className="ar-note warn">The analysis is partial{intro.status_reasons.length ? `: ${intro.status_reasons.slice(0, 2).join(' ')}` : '.'} Parts of what follows can be missing.</p>}
        <nav className="bp-toc" aria-label="Sections">
          {[['tech', 'Technology'], ['structure', 'Structure'], ['core', 'Core files'], ['obs', 'Observations']].map(([id, t]) => <a key={id} href={`#bp-${id}`} onClick={(e) => { e.preventDefault(); document.getElementById(`bp-${id}`)?.scrollIntoView({ block: 'start' }); }}>{t}</a>)}
        </nav>
      </header>

      <section id="bp-tech" className="bp-section" aria-labelledby="h-tech">
        <h2 id="h-tech"><span>01</span> Technology signature</h2>
        <p className="bp-note">{technologies.rules}</p>
        <TechIndex repoKey={repoKey} items={technologies.items} />
        {technologies.other_dependencies_total > 0 && (
          <details className="bp-more">
            <summary>{technologies.other_dependencies_total} other packages without a recognised technology</summary>
            <p className="ar-muted mono bp-wrap">{technologies.other_dependencies.map((d) => `${d.name} (${d.level})`).join(' · ')}</p>
          </details>
        )}
      </section>

      <section id="bp-structure" className="bp-section" aria-labelledby="h-structure">
        <h2 id="h-structure"><span>02</span> System structure</h2>
        <p className="bp-note">{structure.note}</p>
        <ol className="bp-tree">{structure.nodes.map((n) => <Block key={n.id} repoKey={repoKey} n={n} onOpen={onOpen} />)}</ol>
        {structure.omitted > 0 && <p className="ar-muted">{structure.omitted} more components are not listed here. <button type="button" className="ar-inline" onClick={() => onOpen('explorer')}>Open the Dependency Explorer</button></p>}
      </section>

      <section id="bp-core" className="bp-section" aria-labelledby="h-core">
        <h2 id="h-core"><span>03</span> Core files</h2>
        {core_files.preview.length ? (
          <>
            <p className="bp-note">Each file is listed because the analysis found a specific fact about it, given as the reason. Size and number of connections play no part.</p>
            <ul className="bp-files">
              {core_files.preview.map((f) => (
                <li key={f.path}>
                  <button type="button" className="bp-file" onClick={() => onOpen('files', f.path)}>
                    <span className="mono bp-path">{f.path}</span><span className="bp-role">{f.role}</span>
                    <span className="bp-why">{f.why}</span>
                  </button>
                </li>
              ))}
            </ul>
          </>
        ) : <p className="ar-muted">No file has an evidenced role: the analysis found no entry points, routes, data access or integrations. All application files can still be browsed.</p>}
        <p><button type="button" className="ar-button" onClick={() => onOpen('files')}>Explore all {core_files.total} key files</button></p>
      </section>

      <section id="bp-obs" className="bp-section" aria-labelledby="h-obs">
        <h2 id="h-obs"><span>04</span> Observations</h2>
        {observations.length ? (
          <ul className="bp-obs">
            {observations.map((o) => (
              <li key={o.id}>
                <h3>{o.title}</h3>
                <p>{o.detail}</p>
                <div className="ar-muted">
                  {o.tab !== 'overview' && <button type="button" className="ar-inline" onClick={() => onOpen(o.tab)}>See in {{ flow: 'Application Flow', files: 'Key Files', explorer: 'Dependency Explorer', overview: '' }[o.tab]}</button>}
                  {o.evidence_ids.length > 0 && <EvidenceIds repoKey={repoKey} ids={o.evidence_ids} total={o.evidence_ids.length} />}
                </div>
              </li>
            ))}
          </ul>
        ) : <p className="ar-muted">The analysis has nothing notable to add.</p>}
      </section>
    </div>
  );
}

function TechIndex({ repoKey, items }: { repoKey: string; items: Technology[] }) {
  const [open, setOpen] = useState<string | null>(null);
  let last = '';
  return (
    <table className="bp-index">
      <thead><tr><th scope="col">Category</th><th scope="col">Technology</th><th scope="col">Evidence reaches</th><th scope="col">Where</th></tr></thead>
      <tbody>
        {items.map((t) => {
          const head = t.category !== last; last = t.category;
          const key = `${t.category}:${t.name}`;
          return (
            <Fragment key={key}>
              <tr className={open === key ? 'open' : ''}>
                <th scope="row" className="bp-cat">{head ? t.category : ''}</th>
                <td><button type="button" className="bp-name" aria-expanded={open === key} onClick={() => setOpen(open === key ? null : key)}>{t.name}{t.version ? <span className="ar-muted"> {t.version}</span> : null}</button>{t.note && <span className="bp-sub">{t.note}</span>}</td>
                <td><span className={`bp-level l-${t.level}`}>{t.status}</span></td>
                <td>{t.where.length ? <span className="bp-where">{t.where.slice(0, 2).map((w) => <Src key={`${w.file}${w.start_line}`} s={w} />)}</span> : <span className="ar-muted">file extensions</span>}</td>
              </tr>
              {open === key && (
                <tr className="bp-detail"><td /><td colSpan={3}>
                  <p>{t.meaning}</p>
                  <p className="ar-muted">{t.strength}</p>
                  {t.where.length > 2 && <p className="bp-where">{t.where.map((w) => <Src key={`${w.file}${w.start_line}x`} s={w} />)}</p>}
                  <EvidenceIds repoKey={repoKey} ids={t.evidence_ids} total={t.evidence_total} />
                  <AskLink repoKey={repoKey} question={`How does the code use ${t.name}? Which files are responsible?`} />
                </td></tr>
              )}
            </Fragment>
          );
        })}
      </tbody>
    </table>
  );
}

function Block({ repoKey, n, onOpen }: { repoKey: string; n: StructureNode; onOpen: OverviewProps['onOpen'] }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="bp-block" style={{ ['--depth' as string]: n.depth }}>
      <button type="button" className="bp-blockhead" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="mono bp-path">{n.path === '.' ? `${n.name} (repository root)` : n.path}</span>
        <span className="bp-role">{n.kind}</span>
        <span className="ar-muted">{n.files} source file{n.files === 1 ? '' : 's'}</span>
      </button>
      {n.responsibility && <p className="bp-quote">“{n.responsibility}” <cite>quoted from the code</cite></p>}
      {(n.depends_on.length > 0 || n.systems.length > 0) && (
        <p className="bp-rel">
          {n.depends_on.length > 0 && <>imports from {n.depends_on.map((d, i) => <span key={d.id}>{i ? ', ' : ''}<b>{d.name}</b>{d.resolution === 'inferred' ? ' (inferred)' : ''}</span>)}</>}
          {n.depends_on.length > 0 && n.systems.length > 0 && ' · '}
          {n.systems.length > 0 && <>works with <b>{n.systems.join(', ')}</b></>}
        </p>
      )}
      {open && (
        <div className="bp-blockbody">
          {n.key_files.length > 0 ? <ul className="bp-plainlist">{n.key_files.map((k) => <li key={k.path}><button type="button" className="ar-inline mono" onClick={() => onOpen('files', k.path)}>{k.path}</button> <span className="ar-muted">{k.role}</span></li>)}</ul> : <p className="ar-muted">No file here has an evidenced role.</p>}
          <p className="ar-muted">{n.why} <Resolution value={n.resolution} /> · {n.strength}</p>
          {n.warnings.map((w) => <p key={w} className="ar-note warn">{w}</p>)}
          <EvidenceIds repoKey={repoKey} ids={n.evidence_ids} total={n.evidence_ids.length} />
          <p>{n.link && <Src s={n.link} label="Open folder" />} <AskLink repoKey={repoKey} question={`What does the ${n.path === '.' ? 'repository root' : n.path} part do, and which files implement it?`} /></p>
        </div>
      )}
    </li>
  );
}
