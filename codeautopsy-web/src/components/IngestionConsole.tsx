/**
 * IngestionConsole — the analysis page: analyses one repository and shows what the backend is really doing.
 *
 * Stages: fetch → prepare → index, each a backend job polled by `useJobPoller`, then the first request for the overview, which is
 * what "ready" means. A stage is marked done only when that is so, and there is no overall percentage. Fetch and prepare are
 * required; a failed index leaves the overview usable and says what is missing. The detailed report is not written here: it is the
 * slowest part and needs a language model, so it is made on request from its own page. Running it again is safe: the backend skips finished stages, and a job that is
 * already running is followed instead of started twice (so a page reload re-attaches).
 */
import { useEffect, useRef, useState } from 'react';
import { ApiError, apiClient, type JobResponse } from '../api/client';
import { useJobPoller } from '../hooks/useJobPoller';

interface IngestionConsoleProps {
  repoUrl: string;
  /** fetch from GitHub again and redo every stage */
  fresh?: boolean;
  onComplete: (repoKey: string) => void;
  onCancel?: () => void;
}

type StageId = 'ingest' | 'parse' | 'chunk' | 'ready';
type State = 'waiting' | 'queued' | 'running' | 'done' | 'failed';
interface Stage { state: State; detail: string }

/** `failed` says what a failure of the stage means for the user; the backend's own message follows it. */
const STAGES: { id: StageId; title: string; what: string; failed: string }[] = [
  { id: 'ingest', title: 'Fetching repository', what: 'Downloads the files of one commit from GitHub.', failed: 'The files could not be downloaded, so nothing else can run.' },
  { id: 'parse', title: 'Preparing source files', what: 'Reads the code: files, functions, routes and what they use.', failed: 'The code could not be read, so the later stages did not run.' },
  { id: 'chunk', title: 'Building code index', what: 'Makes the code searchable, so questions can be answered from it.', failed: 'You cannot ask questions until this succeeds. The overview still works.' },
  { id: 'ready', title: 'Making repository ready', what: 'Puts the overview together.', failed: 'The overview could not be put together.' },
];
const WAITING: Record<StageId, Stage> = { ingest: { state: 'waiting', detail: '' }, parse: { state: 'waiting', detail: '' }, chunk: { state: 'waiting', detail: '' }, ready: { state: 'waiting', detail: '' } };
const MARK: Record<State, string> = { waiting: '○', queued: '○', running: '●', done: '✓', failed: '✕' };
const LABEL: Record<State, string> = { waiting: 'Waiting', queued: 'Queued', running: 'Running', done: 'Done', failed: 'Failed' };

export default function IngestionConsole({ repoUrl, fresh = false, onComplete, onCancel }: IngestionConsoleProps) {
  const [stages, setStages] = useState(WAITING);
  const [repoKey, setRepoKey] = useState<string | null>(null);
  const [finished, setFinished] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const { pollJobStatus, stopPolling } = useJobPoller();
  const done = useRef(onComplete);                  // the caller may pass a new function on every render; that must not restart the analysis
  useEffect(() => { done.current = onComplete; }, [onComplete]);

  useEffect(() => {
    let cancelled = false;
    const set = (id: StageId, state: State, detail = '') => { if (!cancelled) setStages((s) => ({ ...s, [id]: { state, detail } })); };
    const message = (e: unknown) => (e instanceof Error ? e.message : 'The stage failed.');

    /** Start the stage's job, or follow the one that is already running, and wait for its result. */
    const run = async (id: StageId, key: string | null, start: () => Promise<JobResponse>): Promise<string> => {
      set(id, 'running', 'Starting');
      let jobId: string;
      let detail = '';
      try {
        jobId = (await start()).job_id;
      } catch (e) {
        if (!(e instanceof ApiError && e.status === 409)) throw e;
        const known = key ?? repoUrl.split('/').slice(3, 5).join('__');
        const active = (await apiClient.listJobs(known)).find((j) => j.phase === id && (j.status === 'running' || j.status === 'queued'));
        if (!active) throw e;
        jobId = active.job_id;
      }
      return pollJobStatus(jobId, id, (step) => { detail = step; set(id, 'running', step); }, () => undefined, (status) => { if (status === 'queued') set(id, 'queued', 'Waiting for a free worker.'); else if (status === 'running') set(id, 'running', detail); });
    };

    const pipeline = async () => {
      setStages(WAITING);
      setFinished(false);
      let key: string;
      let stage: StageId = 'ingest';
      try {
        key = await run('ingest', null, () => apiClient.ingestRepo(repoUrl, fresh));
        if (cancelled) return;
        setRepoKey(key);
        set('ingest', 'done', key.replace('__', '/'));
        stage = 'parse';
        await run('parse', key, () => apiClient.parseRepo(key, fresh));
        set('parse', 'done');
      } catch (e) {
        set(stage, 'failed', message(e));
        return;
      }
      if (cancelled) return;
      let complete = true;
      try {
        await run('chunk', key, () => apiClient.chunkRepo(key, fresh));
        set('chunk', 'done');
      } catch (e) {
        complete = false;
        set('chunk', 'failed', message(e));
      }
      if (cancelled) return;
      try {
        set('ready', 'running');
        await apiClient.getBrief(key);
        set('ready', 'done', complete ? '' : 'The overview is ready. Questions are not.');
      } catch (e) {
        complete = false;
        set('ready', 'failed', message(e));
      }
      if (cancelled) return;
      setFinished(true);
      if (complete) done.current(key);
    };

    // deferred so that React's development double-mount does not start the pipeline twice
    const timer = setTimeout(pipeline, 0);
    return () => { cancelled = true; clearTimeout(timer); stopPolling(); };
  }, [repoUrl, attempt, fresh, pollJobStatus, stopPolling]);

  // a failed index does not stop the rest; a failed download or preparation does
  const stopped = stages.ingest.state === 'failed' || stages.parse.state === 'failed';
  const analysed = repoKey !== null && stages.parse.state === 'done';
  const ended = finished || stopped;
  const name = repoUrl.split('/').slice(3, 5).join('/');
  const summary = !ended ? 'You can leave this page. A stage that has started keeps running; the remaining ones start when you come back.'
    : analysed ? 'The repository can be opened, but not everything worked.' : 'The analysis stopped. Retrying continues with the unfinished stages.';
  return (
    <div className="pd-page narrow">
      <header>
        <h1>{ended ? `Analysis of ${name}` : `Analysing ${name}`}</h1>
        <p className="pd-meta pd-mono pd-muted">{repoUrl}</p>
        <p className="pd-lead">{summary}</p>
      </header>
      <ol className="pd-stage-list" aria-live="polite">
        {STAGES.map((s) => {
          const { state, detail } = stages[s.id];
          return (
            <li key={s.id} className={`pd-stage ${state}`}>
              <span className="pd-mark" aria-hidden="true">{MARK[state]}</span><b>{s.title}</b><em>{LABEL[state]}</em>
              <div>{state === 'failed' ? <><p>{s.failed}</p><Detail text={detail} /></> : <p>{detail || s.what}</p>}</div>
            </li>
          );
        })}
      </ol>
      <div className="pd-actions pd-block">
        {analysed && <button type="button" className="pd-button primary" onClick={() => onComplete(repoKey)}>{finished ? 'Open the overview' : 'Open what is ready'}</button>}
        {ended && <button type="button" className={`pd-button ${analysed ? '' : 'primary'}`} onClick={() => setAttempt((n) => n + 1)}>Retry unfinished stages</button>}
        {onCancel && <button type="button" className="pd-button" onClick={onCancel}>All repositories</button>}
      </div>
    </div>
  );
}

/** The backend's message: shown when it is one readable sentence or two, folded when it is a dump. */
function Detail({ text }: { text: string }) {
  if (!text) return null;
  if (text.length <= 220 && !text.includes('\n')) return <p>Reason: {text}</p>;
  return <details className="pd-detail"><summary>Technical detail</summary><pre>{text}</pre></details>;
}
