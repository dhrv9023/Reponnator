/**
 * hooks/followJob.ts — asks for the state of one backend job until it ends.  No React and no `fetch` here, so it runs in a plain test.
 *
 * One failed request does not end the job: the work runs in the backend, and a restart, a sleeping laptop or a busy moment says
 * nothing about it.  Following stops only when the backend says that there is no such job, or when it stays silent for MAX_MISSES
 * requests in a row, about half a minute.
 */
export interface JobState { status: string; error: string | null; repo_key: string }

export const POLL_MS = 1200;
export const MAX_MISSES = 12;

/** Wait before the next request: longer after each miss, at most four seconds. */
export const pause = (misses: number) => Math.min(POLL_MS * (1 + misses * 0.5), 4000);

/** An answer that another try cannot change (the job does not exist), unlike no answer, a full queue or a server error. */
export const isFinal = (status: unknown) => typeof status === 'number' && status >= 400 && status < 500 && status !== 408 && status !== 429;

/** The share of the whole analysis (0–100) that `percent` of one stage stands for. */
export function overall(phase: string, percent: number): number {
  const [from, share] = phase === 'parse' ? [30, 0.25] : phase === 'chunk' ? [55, 0.25] : phase === 'diagram' || phase === 'story' ? [80, 0.2] : [0, 0.3];
  return from + Math.floor(percent * share);
}

export interface Follow<T extends JobState> {
  ask: () => Promise<T>;
  /** called with every answer */
  seen: (state: T) => void;
  /** called when a request got no usable answer and another follows */
  missed?: (misses: number) => void;
  /** true when nobody waits any more */
  stopped: () => boolean;
  wait?: (ms: number) => Promise<void>;
}

const sleep = (ms: number) => new Promise<void>((done) => { setTimeout(done, ms); });

/** The repository key of the finished job.  Rejects with the job's own error, or when it can no longer be followed; never settles once stopped. */
export async function followJob<T extends JobState>({ ask, seen, missed, stopped, wait = sleep }: Follow<T>, phase: string): Promise<string> {
  const never = new Promise<string>(() => undefined);
  let misses = 0;
  for (;;) {
    await wait(pause(misses));
    if (stopped()) return never;
    let state: T;
    try {
      state = await ask();
    } catch (e) {
      if (stopped()) return never;
      misses += 1;
      if (isFinal((e as { status?: unknown } | null)?.status)) throw e;
      if (misses >= MAX_MISSES) throw new Error('The backend stopped answering. The job may still be running: check that the backend is up, then try again.');
      missed?.(misses);
      continue;
    }
    if (stopped()) return never;
    misses = 0;
    seen(state);
    if (state.status === 'complete') return state.repo_key;
    if (state.status === 'failed') throw new Error(state.error || `${phase} job failed.`);
  }
}
