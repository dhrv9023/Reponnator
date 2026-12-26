/**
 * product/RepositoriesPage.tsx — every stored repository, its real state, and what can be done with it.
 *
 * Built from `GET /repos` and `GET /jobs` only (app/repoStatus.ts). A download that never finished has no stored
 * repository, so it is listed from its job. While something is running the page asks again every few seconds.
 */
import { useEffect, useState } from 'react';
import { apiClient, type JobStatusResponse, type RepoSummary } from '../../api/client';
import { repoState } from '../../app/repoStatus';
import { navigate, repositoryUrl, type ViewMode } from './nav';

const WANTED: Partial<Record<ViewMode, string>> = { overview: 'the overview', architecture: 'its structure', story: 'its detailed report' };
const REFRESH_MS = 4000;

interface Row { key: string; repo: RepoSummary | null; jobs: JobStatusResponse[] }

function rowsOf(repos: RepoSummary[], jobs: JobStatusResponse[]): Row[] {
  const stored = new Set(repos.map((r) => r.repo_key));
  const lost = [...new Set(jobs.map((j) => j.repo_key))].filter((k) => k.includes('__') && !stored.has(k));
  const of = (key: string) => jobs.filter((j) => j.repo_key === key);
  return [
    ...lost.map((key) => ({ key, repo: null, jobs: of(key) })),
    ...[...repos].sort((a, b) => b.ingested_at.localeCompare(a.ingested_at)).map((repo) => ({ key: repo.repo_key, repo, jobs: of(repo.repo_key) })),
  ];
}

/** `wanted` is the screen that was asked for without saying which repository. */
export default function RepositoriesPage({ wanted }: { wanted?: ViewMode }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [filter, setFilter] = useState('');
  const [address, setAddress] = useState('');
  const [addressError, setAddressError] = useState('');

  useEffect(() => {
    let live = true;
    let timer = 0;
    const load = async () => {
      try {
        const [{ repos }, jobs] = await Promise.all([apiClient.listRepos(), apiClient.listJobs()]);
        if (!live) return;
        const next = rowsOf(repos, jobs);
        setRows(next);
        setError(null);
        if (jobs.some((j) => j.status === 'running' || j.status === 'queued')) timer = window.setTimeout(load, REFRESH_MS);
      } catch {
        if (live) setError('The backend does not answer. Start it, then try again.');
      }
    };
    void load();
    return () => { live = false; window.clearTimeout(timer); };
  }, [attempt]);

  const add = (e: React.FormEvent) => {
    e.preventDefault();
    const url = repositoryUrl(address);
    if (url) navigate({ view: 'ingestion', source: url });
    else setAddressError(address.trim() ? 'That is not a GitHub repository. Use https://github.com/owner/repository.' : 'Enter a GitHub repository address.');
  };

  const shown = (rows ?? []).filter((r) => r.key.replace('__', '/').includes(filter.trim().toLowerCase()));
  return (
    <div className="pd-page">
      <h1>{wanted ? 'Choose a repository first' : 'Repositories'}</h1>
      <p className="pd-lead">{wanted ? wanted === 'workspace' ? 'Open a repository below, then ask about its code.' : `Open a repository below to see ${WANTED[wanted] ?? 'this page'}.` : 'Repositories analysed on this backend. Open one, or add a public GitHub repository.'}</p>

      <form className="pd-add" onSubmit={add} noValidate>
        <input className="pd-input pd-mono" type="text" value={address} onChange={(e) => { setAddress(e.target.value); setAddressError(''); }} placeholder="https://github.com/owner/repository"
          aria-label="GitHub repository address" aria-invalid={!!addressError} aria-describedby={addressError ? 'add-error' : undefined} autoComplete="off" spellCheck={false} />
        <button type="submit" className="pd-button primary">Analyse</button>
      </form>
      {addressError && <p id="add-error" className="pd-note error" role="alert">{addressError}</p>}

      {error && <p className="pd-note error" role="alert">{error} <button type="button" className="pd-link" onClick={() => setAttempt((n) => n + 1)}>Try again</button></p>}
      {!rows && !error && <p className="pd-block pd-muted" role="status">Loading repositories…</p>}
      {rows?.length === 0 && <p className="pd-block pd-muted">No repository has been analysed yet. Add one above.</p>}
      {rows && rows.length > 0 && (
        <>
          <div className="pd-tools">
            <p className="pd-muted" role="status">{filter ? `${shown.length} of ${rows.length}` : rows.length} {rows.length === 1 ? 'repository' : 'repositories'}</p>
            {rows.length > 6 && <input className="pd-input" type="search" value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Filter by name" aria-label="Filter repositories by name" />}
          </div>
          {shown.length === 0 ? <p className="pd-block pd-muted">No repository name contains “{filter}”.</p> : (
            <table className="pd-table">
              <thead><tr><th scope="col">Repository</th><th scope="col">Status</th><th scope="col">Files</th><th scope="col">Downloaded</th><th scope="col">Actions</th></tr></thead>
              <tbody>{shown.map((row) => <RepoRow key={row.key} row={row} />)}</tbody>
            </table>
          )}
        </>
      )}
      <p className="pd-block pd-muted">New to CodeAutopsy? <button type="button" className="pd-link" onClick={() => navigate({ view: 'academy' })}>Read how it works in the Academy</button></p>
    </div>
  );
}

function RepoRow({ row }: { row: Row }) {
  const { repo, jobs } = row;
  const name = repo ? `${repo.owner}/${repo.name}` : row.key.replace('__', '/');
  const state = repoState(repo, jobs);
  const source = `https://github.com/${name}`;
  const openable = repo?.phases_complete.includes('parse') ?? false;
  const open = () => navigate({ view: 'overview', repo: row.key });
  const analyse = () => navigate({ view: 'ingestion', source });
  return (
    <tr>
      <td>{openable ? <button type="button" className="pd-link name" onClick={open}>{name}</button> : <span className="name">{name}</span>}</td>
      <td><span className={`pd-status ${state.tone}`}>{state.label}</span>{state.detail && <small>{state.detail}</small>}</td>
      <td className="pd-muted">{repo ? `${repo.primary_language} · ${repo.total_files} files` : ''}</td>
      <td className="pd-muted">{repo ? new Date(repo.ingested_at).toLocaleDateString() : ''}</td>
      <td className="act">
        {state.tone === 'run' ? <button type="button" className="pd-link" onClick={analyse} aria-label={`Show progress of ${name}`}>Show progress</button>
          : state.tone !== 'ok' && <button type="button" className="pd-link" onClick={analyse} aria-label={`${state.tone === 'bad' ? 'Retry' : 'Finish'} the analysis of ${name}`}>{state.tone === 'bad' ? 'Retry' : 'Finish analysis'}</button>}
        {openable && <button type="button" className="pd-link" onClick={open} aria-label={`Open ${name}`}>Open</button>}
      </td>
    </tr>
  );
}
