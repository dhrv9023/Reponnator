/**
 * product/nav.ts — move between the product screens.
 *
 * The URL is the source of truth (see App.tsx): push the new one, then raise `popstate` so App and the screen it mounts
 * read it. Only the parameters passed here survive, so one screen's state never leaks into the next.
 */
export type ViewMode = 'hero' | 'repos' | 'ingestion' | 'overview' | 'workspace' | 'story' | 'academy' | 'architecture';

export function navigate(params: { view: ViewMode } & Record<string, string | undefined>) {
  const p = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value) p.set(key, value);
  window.history.pushState(null, '', `${window.location.pathname}?${p}`);
  window.dispatchEvent(new PopStateEvent('popstate'));
  window.scrollTo(0, 0);
}

/**
 * The forms of repository address the backend accepts (ingestion/url_parser.py), returned as a canonical URL, or null.
 * The backend stays the authority; this only answers obvious mistakes without a request.
 */
export function repositoryUrl(input: string): string | null {
  const m = input.trim().match(/^(?:https?:\/\/(?:www\.)?github\.com\/|(?:www\.)?github\.com\/|git@github\.com:)?([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))\/([A-Za-z0-9_.-]+?)(?:\.git)?((?:\/(?:tree|blob)\/[^\s?#]+)?)\/?$/);
  return m && m[2] !== '.' && m[2] !== '..' ? `https://github.com/${m[1]}/${m[2]}${m[3]}` : null;
}

export const isGitHub = (url: string | null | undefined): url is string => !!url && url.startsWith('https://github.com/');
