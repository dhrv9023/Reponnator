/** app/repoStatus.ts — what a repository's state is, from its finished phases and its jobs. Nothing is estimated. */
import type { JobStatusResponse, RepoSummary } from '../api/client';

export type Tone = 'ok' | 'run' | 'warn' | 'bad';
export interface RepoState { tone: Tone; label: string; detail: string }

/** The stages in order. `without` says what a repository lacks until the stage has finished. The detailed report is not one of them:
 *  it is written on request, so a repository without it is complete. */
export const PHASES = [
  { id: 'ingest', doing: 'Fetching repository', without: 'the files' },
  { id: 'parse', doing: 'Preparing source files', without: 'the overview' },
  { id: 'chunk', doing: 'Building code index', without: 'questions about the code' },
] as const;

const active = (j: JobStatusResponse) => j.status === 'running' || j.status === 'queued';
const newest = (jobs: JobStatusResponse[]) => [...jobs].sort((a, b) => (b.started_at ?? '').localeCompare(a.started_at ?? ''));

/** `repo` is null for a repository whose download never finished: only its jobs are known. */
export function repoState(repo: RepoSummary | null, jobs: JobStatusResponse[]): RepoState {
  const phase = (id: string) => PHASES.find((p) => p.id === id);
  const current = jobs.find((j) => j.status === 'running') ?? jobs.find(active);
  if (current) return { tone: 'run', label: current.status === 'queued' ? 'Queued' : 'Analysing', detail: phase(current.phase)?.doing ?? (current.phase === 'story' ? 'Writing the detailed report' : 'Working') };
  const missing = PHASES.filter((p) => !repo?.phases_complete.includes(p.id));
  if (!missing.length) return { tone: 'ok', label: 'Analysed', detail: '' };
  const failed = missing.map((p) => newest(jobs.filter((j) => j.phase === p.id))[0]).find((j) => j?.status === 'failed');
  const lacks = `Without ${missing.map((p) => p.without).join(' and ')}.`;
  if (missing.some((p) => p.id === 'ingest' || p.id === 'parse')) {
    return failed ? { tone: 'bad', label: 'Failed', detail: failed.error ?? '' } : { tone: 'warn', label: 'Not analysed', detail: 'The files are stored, but the analysis has not run.' };
  }
  return { tone: 'warn', label: 'Partial', detail: failed?.error ? `${lacks} ${failed.error}` : lacks };
}
