/** app/useRepoContext.ts — the analysed commit of the open repository, for the header and page titles. One request per
 *  repository; `forgetRepo` drops it after a new analysis. A repository without an analysis simply has no commit. */
import { useEffect, useState } from 'react';
import { apiClient } from '../api/client';

export interface RepoContext { commit: string | null; url: string | null }

const cache = new Map<string, Promise<RepoContext>>();
const NONE: RepoContext = { commit: null, url: null };

export const forgetRepo = (repoKey: string) => { cache.delete(repoKey); };

function load(repoKey: string): Promise<RepoContext> {
  let entry = cache.get(repoKey);
  if (!entry) {
    entry = apiClient.getArchOverview(repoKey).then(({ intro }) => ({ commit: intro.pinned ? intro.commit_sha : null, url: intro.url }));
    cache.set(repoKey, entry);
    entry.catch(() => cache.delete(repoKey));       // asked again next time, e.g. once the backend is up
  }
  return entry;
}

export function useRepoContext(repoKey: string, view = ''): RepoContext {
  const [context, setContext] = useState<{ key: string; value: RepoContext } | null>(null);
  useEffect(() => {
    if (!repoKey) return;
    let live = true;
    load(repoKey).then((value) => live && setContext({ key: repoKey, value }), () => live && setContext(null));
    return () => { live = false; };
  }, [repoKey, view]);
  return context?.key === repoKey ? context.value : NONE;      // never the previous repository's commit
}
