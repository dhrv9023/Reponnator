import { useCallback, useRef } from 'react';
import { apiClient } from '../api/client';
import { followJob, overall } from './followJob';

/**
 * useJobPoller — follows backend jobs (GET /api/jobs/{id}) for as long as the component wants.
 *
 * `pollJobStatus` resolves with the job's repo_key and rejects when the job failed or can no longer be followed (rules and timing:
 * followJob.ts).  Several jobs can be followed at once; following one job a second time replaces the first follower, and
 * `stopPolling` drops all of them.  `phaseName` decides which part of the overall 0–100 progress the job fills.
 */
export function useJobPoller() {
  const followers = useRef(new Map<string, symbol>());

  const stopPolling = useCallback(() => followers.current.clear(), []);

  const pollJobStatus = useCallback(async (
    jobId: string,
    phaseName: string,
    onStepChange: (step: string) => void,
    onProgressChange: (progress: number) => void,
    onStatus?: (status: string) => void,
  ): Promise<string> => {
    const me = Symbol(jobId), active = followers.current;
    active.set(jobId, me);
    let lastStep = '';
    try {
      return await followJob({
        ask: () => apiClient.pollJob(jobId),
        seen: (job) => {
          if (job.current_step && job.current_step !== lastStep) {
            lastStep = job.current_step;
            onStepChange(lastStep);
          }
          onStatus?.(job.status);
          onProgressChange(overall(phaseName, job.progress_percent));
        },
        missed: (n) => {
          if (n < 2) return;                        // one lost request is not worth a message
          lastStep = '';
          onStepChange('The backend does not answer. Trying again.');
        },
        stopped: () => active.get(jobId) !== me,
      }, phaseName);
    } finally {
      if (active.get(jobId) === me) active.delete(jobId);
    }
  }, []);

  return { pollJobStatus, stopPolling };
}
