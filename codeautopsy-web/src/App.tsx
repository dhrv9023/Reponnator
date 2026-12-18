import { useState, useEffect, useCallback } from 'react';
import './index.css';
import VideoBackground from './components/VideoBackground';
import Navbar from './components/Navbar';
import HeroSection from './components/HeroSection';
import Workspace from './components/Workspace';
import HelpChat from './components/HelpChat';
import { StoryPage } from './components/Story';
import { ErrorBoundary } from './components/ErrorBoundary';
import { CommandPalette } from './components/CommandPalette';
import AcademyApp from './academy/AcademyApp';
import ArchitectureApp from './architecture/ArchitectureApp';

type ViewMode = 'hero' | 'ingestion' | 'workspace' | 'story' | 'academy' | 'architecture';

/**
 * App — top-level shell and view router.
 *
 * Routing: there is no router library. The active view is held in React state and
 * mirrored into the URL query string (`?view=<hero|ingestion|architecture|workspace|story|academy>&repo=<owner__repo>`)
 * via `history.pushState`, so views are shareable and the browser back/forward buttons work
 * (see the `popstate` listener). The Engineering Academy keeps its own page in `&page=<slug>`,
 * the architecture workspace its view in `&arch=<components|context|flow|deployment>`.
 *
 * State: `view` (which screen), `activeRepoKey` (repo shown in workspace/story; persisted in
 * localStorage), `isDark` (theme; toggles the `dark` class on <html>, which flips the CSS variables
 * in index.css), `cmdPaletteOpen` (Ctrl/Cmd+K palette).
 *
 * Data flow: this component does no API calls itself; child views use `api/client.ts`.
 */
export default function App() {
  const [view, setViewInternal] = useState<ViewMode>('hero');
  const [isDark, setIsDark] = useState<boolean>(true);
  const [activeRepoKey, setActiveRepoKey] = useState<string>('karpathy__nanogpt');
  const [cmdPaletteOpen, setCmdPaletteOpen] = useState<boolean>(false);

  // Sync state to URL search parameters for shareable links & browser history
  const setView = useCallback((newView: ViewMode, repo?: string) => {
    setViewInternal(newView);
    const targetRepo = repo || activeRepoKey;
    const params = new URLSearchParams(window.location.search);
    params.set('view', newView);
    params.set('repo', targetRepo);
    const newUrl = `${window.location.pathname}?${params.toString()}`;
    window.history.pushState({ view: newView, repo: targetRepo }, '', newUrl);
  }, [activeRepoKey]);

  // Load theme and initial URL state on startup
  useEffect(() => {
    const savedTheme = localStorage.getItem('theme') || 'dark';
    const darkActive = savedTheme === 'dark';
    setIsDark(darkActive);
    if (darkActive) {
      document.documentElement.classList.add('dark');
    } else {
      document.documentElement.classList.remove('dark');
    }
    
    // Parse URL search params
    const params = new URLSearchParams(window.location.search);
    const urlView = params.get('view') as ViewMode | null;
    const urlRepo = params.get('repo');

    if (urlRepo) {
      setActiveRepoKey(urlRepo);
      localStorage.setItem('activeRepoKey', urlRepo);
    } else {
      const savedRepo = localStorage.getItem('activeRepoKey');
      if (savedRepo) {
        setActiveRepoKey(savedRepo);
      }
    }

    if (urlView && ['hero', 'ingestion', 'workspace', 'story', 'academy', 'architecture'].includes(urlView)) {
      setViewInternal(urlView);
    }
  }, []);

  // Listen for browser popstate (back/forward navigation)
  useEffect(() => {
    const handlePopState = (e: PopStateEvent) => {
      if (e.state && e.state.view) {
        setViewInternal(e.state.view);
        if (e.state.repo) {
          setActiveRepoKey(e.state.repo);
        }
      }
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

  const handleRepoChange = (repoKey: string) => {
    setActiveRepoKey(repoKey);
    localStorage.setItem('activeRepoKey', repoKey);
  };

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

  return (
    <ErrorBoundary>
      {/* Layer 0 — full-screen dynamic 3D holographic background */}
      {view !== 'workspace' && view !== 'story' && view !== 'academy' && view !== 'architecture' && <VideoBackground isDark={isDark} />}

      {/* Layer 10 — dynamic fixed navbar */}
      <Navbar
        currentView={view}
        setView={setView}
        isDark={isDark}
        toggleTheme={toggleTheme}
        activeRepoKey={activeRepoKey}
      />

      {/* Main view router with ErrorBoundary protection */}
      <main style={{ minHeight: '100vh' }}>
        {view === 'academy' ? (
          <AcademyApp />
        ) : view === 'architecture' ? (
          <ArchitectureApp key={activeRepoKey} repoKey={activeRepoKey} />
        ) : view === 'story' ? (
          <StoryPage repoKey={activeRepoKey} />
        ) : view !== 'workspace' ? (
          <HeroSection
            currentView={view}
            setView={setView}
            isDark={isDark}
            onIngestComplete={(key) => {
              handleRepoChange(key);
              setView('architecture', key);
            }}
          />
        ) : (
          <Workspace repoKey={activeRepoKey} isDark={isDark} />
        )}
      </main>

      {/* Floating help chat widget */}
      <HelpChat />

      {/* Global Command Palette (⌘K) */}
      <CommandPalette
        isOpen={cmdPaletteOpen}
        onClose={() => setCmdPaletteOpen(false)}
        onSelectView={(v) => setView(v)}
        onSelectRepo={(r) => {
          handleRepoChange(r);
          setView('architecture', r);
        }}
        currentRepo={activeRepoKey}
      />
    </ErrorBoundary>
  );
}
