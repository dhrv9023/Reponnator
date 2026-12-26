import { lazy, Suspense, useState, useEffect, useCallback, useRef } from 'react';
import './index.css';
import VideoBackground from './components/VideoBackground';
import Navbar from './components/Navbar';
import HeroSection from './components/HeroSection';
import AskPage from './components/product/AskPage';
import OverviewPage from './components/product/OverviewPage';
import { navigate, type ViewMode } from './components/product/nav';
import './components/product/product.css';
import RepositoriesPage from './components/product/RepositoriesPage';
import IngestionConsole from './components/IngestionConsole';
import SourcePanel from './components/product/SourcePanel';
import AppHeader from './app/AppHeader';
import { forgetRepo } from './app/useRepoContext';
import { OPEN_HELP } from './components/HelpChat/openHelp';
import './app/tokens.css';
import './app/app.css';
import HelpChat from './components/HelpChat';
import { StoryPage } from './components/Story';
import { ErrorBoundary } from './components/ErrorBoundary';
import { CommandPalette } from './components/CommandPalette';

// The two largest screens are loaded when they are first opened, not with the homepage
const AcademyApp = lazy(() => import('./academy/AcademyApp'));
const ArchitectureApp = lazy(() => import('./architecture/ArchitectureApp'));

const VIEWS: ViewMode[] = ['hero', 'repos', 'ingestion', 'overview', 'workspace', 'story', 'academy', 'architecture'];
/** Screens that are about one repository; without one there is nothing to show. */
const REPO_VIEWS: ViewMode[] = ['overview', 'workspace', 'story', 'architecture'];

/** Browser tab titles. The Academy names its own page, and the homepage keeps the title of index.html. */
const HOME_TITLE = document.title;
const TITLES: Partial<Record<ViewMode, string>> = { repos: 'Repositories', ingestion: 'Analysis', overview: 'Overview', workspace: 'Ask your Codebase', story: 'Detailed report', architecture: 'Structure and dependency map' };
/** Secondary screens of a repository: reached from its Overview, and leading back to it. */
const DEEPER: ViewMode[] = ['story', 'architecture'];

/** The screen and repository the current URL names. The URL, not `history.state`, is the source of truth: the entry a
 *  visitor lands on has no state, and Back to it must still restore the page. */
function readRoute(): { view: ViewMode; repo: string; url: string } {
  const params = new URLSearchParams(window.location.search);
  const view = params.get('view') as ViewMode | null;
  return { view: view && VIEWS.includes(view) ? view : 'hero', repo: params.get('repo') || localStorage.getItem('activeRepoKey') || '', url: params.get('source') || '' };
}

/**
 * App — top-level shell and view router.
 *
 * Routing: there is no router library. The active view is held in React state and
 * mirrored into the URL query string (`?view=<hero|repos|ingestion|overview|architecture|workspace|story|academy>&repo=<owner__repo>`;
 * `workspace` is Ask your Codebase; `architecture` and `story` are secondary, linked from the Overview, and `ingestion` carries the repository address in `&source=`; Vite reserves `url`)
 * via `history.pushState`, so views are shareable and the browser back/forward buttons work
 * (see the `popstate` listener). The Engineering Academy keeps its own page in `&page=<slug>`,
 * the architecture workspace its view in `&arch=<components|context|flow|deployment>`.
 *
 * Two shells: the public homepage (`hero`) keeps `Navbar`, the animated background and the floating help button; every other
 * screen is inside `.app` (app/tokens.css, app/app.css) with `AppHeader`. Homepage styles never depend on `.app`.
 *
 * State: `view` (which screen), `activeRepoKey` (repo shown in workspace/story; persisted in
 * localStorage), `isDark` (theme; toggles the `dark` class on <html>, which flips the CSS variables
 * in index.css), `cmdPaletteOpen` (Ctrl/Cmd+K palette).
 *
 * Data flow: this component does no API calls itself; child views use `api/client.ts`.
 */
export default function App() {
  const [view, setViewInternal] = useState<ViewMode>(() => readRoute().view);
  const [isDark, setIsDark] = useState<boolean>(true);
  const [activeRepoKey, setActiveRepoKey] = useState<string>(() => readRoute().repo);
  const [analysisUrl, setAnalysisUrl] = useState<string>(() => readRoute().url);
  const fresh = new URLSearchParams(window.location.search).get('fresh') === '1';
  const [cmdPaletteOpen, setCmdPaletteOpen] = useState<boolean>(false);

  // Every change of screen goes through the URL; the popstate listener below applies it
  const setView = useCallback((newView: ViewMode, repo?: string) => {
    navigate({ view: newView, repo: repo || activeRepoKey });
  }, [activeRepoKey]);

  // Load theme on startup, and remember the repository a deep link named
  useEffect(() => {
    const savedTheme = localStorage.getItem('theme') || 'dark';
    const darkActive = savedTheme === 'dark';
    setIsDark(darkActive);
    if (darkActive) {
      document.documentElement.classList.add('dark');
    } else {
      document.documentElement.classList.remove('dark');
    }

    const urlRepo = new URLSearchParams(window.location.search).get('repo');
    if (urlRepo) localStorage.setItem('activeRepoKey', urlRepo);
  }, []);

  // Browser back/forward: show whatever the URL now says
  useEffect(() => {
    const handlePopState = () => {
      const route = readRoute();
      setViewInternal(route.view);
      setActiveRepoKey(route.repo);
      setAnalysisUrl(route.url);
      if (route.repo) localStorage.setItem('activeRepoKey', route.repo);
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  // Listen for ⌘K / Ctrl+K keyboard shortcut
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCmdPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const closePalette = useCallback(() => setCmdPaletteOpen(false), []);
  const openRepo = useCallback((repoKey: string) => navigate({ view: 'overview', repo: repoKey }), []);

  const toggleTheme = () => {
    const newDark = !isDark;
    setIsDark(newDark);
    if (newDark) {
      document.documentElement.classList.add('dark');
      localStorage.setItem('theme', 'dark');
    } else {
      document.documentElement.classList.remove('dark');
      localStorage.setItem('theme', 'light');
    }
  };

  const home = view === 'hero' || (view === 'ingestion' && !analysisUrl);
  const repoName = activeRepoKey.replace('__', '/');
  const main = useRef<HTMLElement>(null);

  // Name the tab after the screen
  useEffect(() => {
    if (home) document.title = HOME_TITLE;
    else if (view !== 'academy') document.title = [TITLES[view], REPO_VIEWS.includes(view) && repoName, 'CodeAutopsy'].filter(Boolean).join(' · ');
  }, [home, view, repoName]);

  // After a change of screen the control that was used is gone: continue from the new content
  const shown = useRef(view);
  useEffect(() => {
    if (shown.current !== view && !home) main.current?.focus({ preventScroll: true });
    shown.current = view;
  }, [view, home]);

  const palette = (
    <CommandPalette
      isOpen={cmdPaletteOpen}
      onClose={closePalette}
      onSelectView={setView}
      onSelectRepo={openRepo}
      currentRepo={activeRepoKey}
    />
  );

  if (home) {
    return (
      <ErrorBoundary>
        {/* Layer 0 — full-screen dynamic 3D holographic background */}
        <VideoBackground isDark={isDark} />
        {/* Layer 10 — dynamic fixed navbar */}
        <Navbar currentView="hero" setView={setView} isDark={isDark} toggleTheme={toggleTheme} activeRepoKey={activeRepoKey} />
        <main style={{ minHeight: '100vh' }}>
          <HeroSection
            currentView="hero"
            isDark={isDark}
            analysisUrl={analysisUrl}
            fresh={fresh}
            onAnalyse={(url) => navigate({ view: 'ingestion', source: url })}
            onCancel={() => navigate({ view: 'hero' })}
            onIngestComplete={openRepo}
          />
        </main>
        <HelpChat />
        {palette}
      </ErrorBoundary>
    );
  }

  return (
    <ErrorBoundary>
      <div className="app">
        <AppHeader view={view} repoKey={activeRepoKey} isDark={isDark} onTheme={toggleTheme} onSearch={() => setCmdPaletteOpen(true)} onHelp={() => window.dispatchEvent(new Event(OPEN_HELP))} />
        <main id="main" className="app-main" ref={main} tabIndex={-1}>
          {activeRepoKey && DEEPER.includes(view) && (
            <nav className="app-back" aria-label="Back"><a href={`?${new URLSearchParams({ view: 'overview', repo: activeRepoKey })}`} onClick={(e) => { if (e.ctrlKey || e.metaKey || e.shiftKey) return; e.preventDefault(); openRepo(activeRepoKey); }}>← Overview</a><span>{TITLES[view]}</span></nav>
          )}
          <Suspense fallback={<p className="pd-page pd-muted" role="status">Loading…</p>}>
          {view === 'academy' ? <AcademyApp />
            : view === 'ingestion' ? (
              <IngestionConsole key={analysisUrl} repoUrl={analysisUrl} fresh={fresh} onCancel={() => navigate({ view: 'repos' })}
                onComplete={(key) => { forgetRepo(key); openRepo(key); }} />
            )
            : view === 'repos' ? <RepositoriesPage />
            : !activeRepoKey ? <RepositoriesPage wanted={view} />
            : view === 'overview' ? <OverviewPage key={activeRepoKey} repoKey={activeRepoKey} />
            : view === 'architecture' ? <ArchitectureApp key={activeRepoKey} repoKey={activeRepoKey} />
            : view === 'story' ? <StoryPage key={activeRepoKey} repoKey={activeRepoKey} />
            : <AskPage key={activeRepoKey} repoKey={activeRepoKey} />}
          </Suspense>
        </main>
        {activeRepoKey && <SourcePanel key={`${activeRepoKey} ${view}`} repoKey={activeRepoKey} />}
      </div>
      <HelpChat launcher={false} />
      {palette}
    </ErrorBoundary>
  );
}
