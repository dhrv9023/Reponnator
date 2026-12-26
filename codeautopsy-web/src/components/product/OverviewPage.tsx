/**
 * product/OverviewPage.tsx — a short briefing on one repository: what it is, what it is built with, where to start reading and
 * how it works. Enough to know what to ask; the questions themselves belong to Ask your Codebase.
 *
 * Everything shown comes from two requests: the manifest and `GET /architecture/{key}/brief` (architecture/brief.py), which
 * selects it from the analysis without a language model. Nothing is inferred in the browser, and a part without evidence says so.
 */
import { useEffect, useState } from 'react';
import { ApiError, apiClient, type Brief, type Link, type RepoDetailResponse, type StackItem } from '../../api/client';
import { isGitHub, navigate, type ViewMode } from './nav';
import { openSource } from './source';

type Loaded = { repo: RepoDetailResponse; brief: Brief | null; problem: string | null };

async function load(repoKey: string): Promise<Loaded> {
  const [repo, brief] = await Promise.allSettled([apiClient.getRepoDetail(repoKey), apiClient.getBrief(repoKey)]);
  if (repo.status === 'rejected') throw repo.reason;
  return { repo: repo.value, brief: brief.status === 'fulfilled' ? brief.value : null, problem: brief.status === 'rejected' ? (brief.reason as Error).message : null };
}

const open = (l: Link, label?: string) => openSource({ path: l.file, start: l.start_line, end: l.end_line, label });

export default function OverviewPage({ repoKey }: { repoKey: string }) {
  const [data, setData] = useState<Loaded | null>(null);
  const [status, setStatus] = useState<number | null>(null);        // of the failed request; 0 when the backend did not answer
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    setData(null);
    setStatus(null);
    load(repoKey).then(
      (d) => live && setData(d),
      (e: unknown) => {
        if (!live) return;
        const code = e instanceof ApiError ? e.status : 0;
        if (code === 404 && localStorage.getItem('activeRepoKey') === repoKey) localStorage.removeItem('activeRepoKey');      // not a repository to come back to
        setStatus(code);
      },
    );
    return () => { live = false; };
  }, [repoKey, attempt]);

  if (status !== null) {
    return (
      <div className="pd-page" role="alert">
        <h1>{status === 404 ? 'This repository has not been analysed' : status === 0 ? 'The backend does not answer' : 'The overview could not be loaded'}</h1>
        <p className="pd-lead">{status === 404 ? `Nothing is stored for ${repoKey.replace('__', '/')}. Add it from the repositories page.` : status === 0 ? 'Start the CodeAutopsy backend on this computer, then try again.' : 'Try again. If it keeps failing, analyse the repository again.'}</p>
        <div className="pd-actions pd-gap">
          <button type="button" className="pd-button primary" onClick={() => setAttempt((n) => n + 1)}>Try again</button>
          <button type="button" className="pd-button" onClick={() => navigate({ view: 'repos' })}>All repositories</button>
        </div>
      </div>
    );
  }
  if (!data) return <div className="pd-page"><h1>{repoKey.replace('__', '/')}</h1><p className="pd-lead" role="status">Loading the overview…</p></div>;

  const { repo, brief, problem } = data;
  const url = isGitHub(brief?.url) ? brief.url : `https://github.com/${repo.owner}/${repo.name}`;
  const commit = brief?.pinned ? brief.commit_sha : null;
  const indexed = repo.phases_complete.includes('chunk');
  const analyse = (fresh?: string) => navigate({ view: 'ingestion', source: url, repo: repoKey, fresh });

  return (
    <div className="pd-page brief">
      <header className="pd-head">
        <div>
          <h1>{repo.owner}/{repo.name}</h1>
          <div className="pd-meta pd-muted">
            <span className={`pd-status ${brief && indexed ? 'ok' : 'warn'}`}>{brief ? (indexed ? 'Ready' : 'Ready to read, not to question') : 'Not analysed'}</span>
            <span>{repo.branch} {commit ? <>at <a className="pd-mono" href={`${url}/tree/${commit}`} target="_blank" rel="noopener noreferrer">{commit.slice(0, 7)}</a></> : '(commit not recorded)'}</span>
          </div>
        </div>
        <div className="pd-actions">
          {!brief ? <button type="button" className="pd-button primary" onClick={() => analyse()}>Analyse this repository</button>
            : indexed ? <button type="button" className="pd-button primary" onClick={() => navigate({ view: 'workspace', repo: repoKey })}>Ask your codebase</button>
            : <button type="button" className="pd-button primary" onClick={() => analyse()}>Build the code index</button>}
        </div>
      </header>

      {!brief && <p className="pd-note error" role="alert">The files are stored, but there is no overview yet. {problem}</p>}
      {brief && !brief.pinned && <p className="pd-note">The commit was not recorded when this repository was fetched, so nothing links to GitHub. <button type="button" className="pd-link" onClick={() => analyse('1')}>Fetch it again</button></p>}
      {brief?.limits.map((l) => <p key={l} className="pd-note">{l}</p>)}
      {brief && <Briefing brief={brief} repoKey={repoKey} />}
    </div>
  );
}

function Briefing({ brief: { about, stack, files, how, structure }, repoKey }: { brief: Brief; repoKey: string }) {
  const more: [ViewMode, string, string][] = [['architecture', 'Structure and dependency map', 'For a closer technical look'], ['story', 'Detailed report', 'Longer, with the evidence of every statement']];
  return (
    <>
      <section className="pd-block">
        <h2>What this project does</h2>
        {about.description && <p className="pd-read">{about.description}</p>}
        {about.readme && <p className="pd-read">{about.readme.text}</p>}
        {!about.description && !about.readme && <p className="pd-read">The repository does not describe itself: it has no usable README text or description.</p>}
        <p className="pd-muted pd-from">
          {about.description || about.readme ? <>In the project’s own words: {about.description && 'GitHub description'}{about.description && about.readme && ', '}{about.readme && <button type="button" className="pd-link" onClick={() => open(about.readme!.source)}>{about.readme.source.file}</button>}. </> : null}
          {about.code && <>From the files: {about.code}</>}
        </p>
      </section>

      <section className="pd-block">
        <h2>Technology stack</h2>
        {stack.groups.length === 0 ? <p className="pd-muted">No language, framework or service was recognised.</p> : (
          <dl className="pd-stack">
            {stack.groups.map((g) => <div key={g.title}><dt>{g.title}</dt><dd><ul>{g.items.map((i) => <Tech key={i.name} item={i} />)}</ul></dd></div>)}
          </dl>
        )}
        {stack.more.length > 0 && <details className="pd-detail"><summary>{stack.more.length} other {stack.more.length === 1 ? 'library' : 'libraries'}</summary><ul className="pd-tech">{stack.more.map((i) => <Tech key={i.name} item={i} />)}</ul></details>}
      </section>

      <section className="pd-block">
        <h2>Start here: important files</h2>
        {files.length === 0 ? <p className="pd-muted">Nothing in the code shows which file to read first.</p> : (
          <ol className="pd-list pd-files">
            {files.map((f) => (
              <li key={f.path}>
                <button type="button" className="pd-link pd-mono" onClick={() => open(f.source, f.role)}>{f.path}</button>
                <b>{f.role}</b>
                <p>{f.why}</p>
              </li>
            ))}
          </ol>
        )}
      </section>

      <section className="pd-block">
        <h2>How it works</h2>
        {how.steps.length === 0 && !how.trace ? <p className="pd-muted">The code does not show a flow that could be described without guessing.</p> : (
          <dl className="pd-stack">
            {how.steps.map((s) => (
              <div key={s.title}><dt>{s.title}</dt><dd>{s.text}{' '}
                <span className="pd-where">{s.sources.map((l) => <button key={`${l.file}${l.start_line}`} type="button" className="pd-link pd-mono" onClick={() => open(l, s.title)}>{l.file}</button>)}</span></dd></div>
            ))}
            {how.trace && (
              <div><dt>One example</dt><dd>
                <ol className="pd-trace">{how.trace.steps.map((s, i) => (
                  <li key={i}>{s.kind === 'store' && <span className="pd-muted">{how.trace!.verb} </span>}{s.source ? <button type="button" className="pd-link pd-mono" onClick={() => open(s.source!, s.label)}>{s.label}</button> : <span>{s.label}</span>}</li>
                ))}</ol>
                <p className="pd-muted">Calls written in the code. Nothing was run.</p>
              </dd></div>
            )}
          </dl>
        )}
      </section>

      {structure.length > 0 && (
        <details className="pd-block pd-fold">
          <summary>Project structure</summary>
          <ul className="pd-tree">{structure.map((f) => <li key={f.path} style={{ paddingLeft: f.depth * 20 }}><span className="pd-mono">{f.depth ? f.path.split('/').pop() : f.path}/</span> <span className="pd-muted">{f.files} {f.files === 1 ? 'file' : 'files'}{f.note ? `, ${f.note}` : ''}</span></li>)}</ul>
        </details>
      )}

      <p className="pd-block pd-deeper pd-muted">Go deeper:{' '}
        {more.map(([view, label, title]) => <a key={view} title={title} href={`?${new URLSearchParams({ view, repo: repoKey })}`} onClick={(e) => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); navigate({ view, repo: repoKey }); }}>{label}</a>)}
      </p>
    </>
  );
}

/** A technology and how it is known: declared in a manifest is not the same as used in code. */
function Tech({ item: { name, basis, source } }: { item: StackItem }) {
  return <li>{name}{basis && <> <span className="pd-muted">{source ? <button type="button" className="pd-basis" aria-label={`${name}: ${basis}. View source`} onClick={() => open(source, name)}>{basis}</button> : basis}</span></>}</li>;
}
