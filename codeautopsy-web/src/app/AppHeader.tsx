/**
 * app/AppHeader.tsx — the header of every screen except the public homepage (which keeps components/Navbar.tsx).
 *
 * Two groups: the open repository with its two screens, and the product (repositories, search, help, theme). The
 * technical views are linked from the Overview; the Academy is in the search, the small-screen menu and the repositories page.
 * Links are real links to the same `?view=` addresses, so they can be opened in a new tab.
 */
import { useEffect, useRef, useState } from 'react';
import { navigate, type ViewMode } from '../components/product/nav';
import { useRepoContext } from './useRepoContext';

const REPO_LINKS: [ViewMode, string][] = [['overview', 'Overview'], ['workspace', 'Ask your Codebase']];
const GLOBAL_LINKS: [ViewMode, string][] = [['repos', 'Repositories']];
const MENU_LINKS: [ViewMode, string][] = [...GLOBAL_LINKS, ['academy', 'Academy']];
const SHORTCUT = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘K' : 'Ctrl K';

interface Props { view: ViewMode; repoKey: string; isDark: boolean; onTheme: () => void; onSearch: () => void; onHelp: () => void }

export default function AppHeader({ view, repoKey, isDark, onTheme, onSearch, onHelp }: Props) {
  const [menu, setMenu] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const { commit, url } = useRepoContext(repoKey, view);
  const repo = repoKey.replace('__', '/');

  useEffect(() => {
    if (!menu) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { setMenu(false); menuButton.current?.focus(); } };
    const wide = window.matchMedia('(min-width: 961px)');
    const close = () => setMenu(false);
    window.addEventListener('keydown', key);
    wide.addEventListener('change', close);
    return () => { window.removeEventListener('keydown', key); wide.removeEventListener('change', close); };
  }, [menu]);

  const link = ([target, label]: [ViewMode, string], repoLink: boolean) => {
    const to: { view: ViewMode } & Record<string, string> = repoLink ? { view: target, repo: repoKey } : { view: target };
    return (
      <a key={target} href={`?${new URLSearchParams(to)}`} aria-current={view === target ? 'page' : undefined}
        onClick={(e) => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); setMenu(false); navigate(to); }}>{label}</a>
    );
  };

  return (
    <>
      <header className="app-header">
        <a className="app-skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById('main')?.focus(); }}>Skip to content</a>
        <a className="app-brand" href="?" onClick={(e) => { if (e.ctrlKey || e.metaKey) return; e.preventDefault(); navigate({ view: 'hero' }); }} aria-label="CodeAutopsy homepage">CodeAutopsy</a>
        {repoKey && (
          <div className="app-repo">
            <a className="app-repo-name" href={`?${new URLSearchParams({ view: 'overview', repo: repoKey })}`} title={`${repo}: overview`} onClick={(e) => { if (e.ctrlKey || e.metaKey) return; e.preventDefault(); setMenu(false); navigate({ view: 'overview', repo: repoKey }); }}><span className="app-owner">{repo.split('/')[0]}/</span>{repo.split('/')[1]}</a>
            <button type="button" className="app-tool wide" aria-label={`Switch repository, now ${repo}`} title="Switch repository" onClick={onSearch}>
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="M3 4.5 6 1.5l3 3M3 7.5l3 3 3-3" /></svg>
            </button>
            {commit && <a className="app-commit" href={`${url}/tree/${commit}`} target="_blank" rel="noopener noreferrer" title={`Analysed at commit ${commit}`}>{commit.slice(0, 7)}</a>}
          </div>
        )}
        {repoKey && <nav className="app-links" aria-label={`Repository ${repo}`}>{REPO_LINKS.map((l) => link(l, true))}</nav>}
        <div className="app-global">
          <nav className="app-links" aria-label="CodeAutopsy">{GLOBAL_LINKS.map((l) => link(l, false))}</nav>
          <div className="app-tools">
            <button type="button" className="app-tool boxed" onClick={onSearch} aria-keyshortcuts="Control+K Meta+K" aria-label="Search">
              <svg className="app-search-icon" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true"><circle cx="7" cy="7" r="4.5" /><path d="m10.5 10.5 3.5 3.5" /></svg>
              <span>Search</span> <kbd>{SHORTCUT}</kbd></button>
            <button type="button" className="app-tool wide" onClick={onHelp}>Help</button>
            <button type="button" className="app-tool app-theme" onClick={onTheme} aria-label={isDark ? 'Use the light theme' : 'Use the dark theme'} title={isDark ? 'Light theme' : 'Dark theme'}>
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                {isDark ? <><circle cx="12" cy="12" r="4.5" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></> : <path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z" />}
              </svg>
            </button>
            <button ref={menuButton} type="button" className="app-tool app-menu-button" aria-expanded={menu} aria-controls="app-menu" aria-label={menu ? 'Close menu' : 'Open menu'} onClick={() => setMenu(!menu)}>
              <svg width="18" height="18" viewBox="0 0 18 18" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true"><path d={menu ? 'M4 4l10 10M14 4 4 14' : 'M2 5h14M2 9h14M2 13h14'} /></svg>
            </button>
          </div>
        </div>
      </header>
      {menu && (
        <nav id="app-menu" className="app-menu" aria-label="Menu">
          {repoKey && <><h2>{repo}{commit ? ` at ${commit.slice(0, 7)}` : ''}</h2><ul>{REPO_LINKS.map((l) => <li key={l[0]}>{link(l, true)}</li>)}</ul></>}
          <h2>CodeAutopsy</h2>
          <ul>{MENU_LINKS.map((l) => <li key={l[0]}>{link(l, false)}</li>)}<li><button type="button" onClick={() => { setMenu(false); onHelp(); }}>Help</button></li><li className="app-menu-theme"><button type="button" onClick={onTheme}>{isDark ? 'Use the light theme' : 'Use the dark theme'}</button></li></ul>
        </nav>
      )}
    </>
  );
}
