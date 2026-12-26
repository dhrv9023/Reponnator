import type { ViewRef } from './types';

/** Open an architecture view inside the app (the browser's back button returns to the story). */
export function openView(repoKey: string, v: ViewRef) {
  const p = new URLSearchParams({ view: 'architecture', repo: repoKey, arch: v.view });
  if (v.entry) p.set('entry', v.entry);
  if (v.node) p.set('node', v.node);
  if (v.edge) p.set('edge', v.edge);
  v.expanded.forEach((e) => p.append('expanded', e));
  window.history.pushState({ view: 'architecture', repo: repoKey }, '', `${window.location.pathname}?${p}`);
  window.dispatchEvent(new PopStateEvent('popstate'));
}
