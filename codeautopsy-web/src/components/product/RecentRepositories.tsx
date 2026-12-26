/** product/RecentRepositories.tsx — the repositories this backend has really analysed, newest first. */
import { useEffect, useState } from 'react';
import { apiClient, type RepoSummary } from '../../api/client';
import { navigate } from './nav';
import './product.css';

export default function RecentRepositories() {
  const [repos, setRepos] = useState<RepoSummary[] | null | 'offline'>(null);
  useEffect(() => {
    let live = true;
    apiClient.listRepos().then(
      (r) => live && setRepos([...r.repos].sort((a, b) => b.ingested_at.localeCompare(a.ingested_at)).slice(0, 5)),
      () => live && setRepos('offline'),
    );
    return () => { live = false; };
  }, []);

  if (repos === 'offline') return <p className="pd-muted" style={{ marginTop: 12 }} role="status">The backend is not running, so a repository cannot be analysed yet.</p>;
  if (!repos?.length) return <p className="pd-muted" style={{ marginTop: 12 }}>Public GitHub repositories only. No account or payment.</p>;
  return (
    <div style={{ marginTop: 20 }}>
      <p className="pd-muted" style={{ marginBottom: 6 }}>Already analysed</p>
      <ul className="pd-list">{repos.map((r) => (
        <li key={r.repo_key}><button type="button" className="pd-row" onClick={() => navigate({ view: 'overview', repo: r.repo_key })}>
          <span className="pd-mono">{r.owner}/{r.name}</span><span>{r.primary_language} · {r.total_files} files{r.phases_complete.includes('parse') ? '' : ' · not analysed'}</span>
        </button></li>
      ))}</ul>
    </div>
  );
}
