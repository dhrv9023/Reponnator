/**
 * useStoryData — the stored evidence-backed story of one repository, and a way to (re)generate it.
 *
 * There is no demo or fallback story: when the API has none, the page says so. A generation job that fails still leaves
 * the facts-only page the backend saved, and the page shows that status; it is never shown as a narrative.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { agreeToCloud, ApiError, apiClient } from '../../api/client';
import type { StoryEnvelope } from './types';

/** The step the job reports. Its percentage is a position in the list of steps, not measured work, so it is not shown. */
export type Generating = { step: string } | null;

export function useStoryData(repoKey?: string) {
  const [envelope, setEnvelope] = useState<StoryEnvelope | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [generating, setGenerating] = useState<Generating>(null);
  const [jobError, setJobError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  const load = useCallback(async () => {
    if (!repoKey) { setLoading(false); setError('No repository selected.'); return; }
    setLoading(true);
    try {
      setEnvelope(await apiClient.getStory(repoKey));
      setError(null);
    } catch (e) {
      setEnvelope(null);
      setError(e instanceof Error ? e.message : 'Could not load the story.');
    } finally {
      setLoading(false);
    }
  }, [repoKey]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => () => { if (timer.current) clearInterval(timer.current); }, []);

  const generate = useCallback(async (force: boolean) => {
    if (!repoKey) return;
    setJobError(null);
    setGenerating({ step: 'Starting' });
    try {
      const start = () => apiClient.generateStory(repoKey, force);
      const job = await start().catch((e: unknown) => {
        if (!(e instanceof ApiError) || !e.cloudModel) throw e;
        if (!window.confirm(`${e.message}\n\nSend it to the cloud model?`)) throw new Error('Nothing was sent.');
        agreeToCloud(e.cloudModel);
        return start();
      });
      await new Promise<void>((resolve) => {
        timer.current = setInterval(async () => {
          try {
            const s = await apiClient.pollJob(job.job_id);
            setGenerating({ step: s.current_step || s.status });
            if (s.status === 'complete' || s.status === 'failed') {
              if (timer.current) clearInterval(timer.current);
              if (s.status === 'failed') setJobError(s.error || 'Story generation failed.');
              resolve();
            }
          } catch (e) {
            if (timer.current) clearInterval(timer.current);
            setJobError(e instanceof Error ? e.message : 'Lost contact with the job.');
            resolve();
          }
        }, 1200);
      });
    } catch (e) {
      setJobError(e instanceof Error ? e.message : 'Could not start story generation.');
    }
    setGenerating(null);
    await load();
  }, [repoKey, load]);

  return { envelope, loading, error, generating, jobError, generate, reload: load };
}
