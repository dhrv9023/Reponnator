import { useState } from 'react';
import ThemeToggle from './ThemeToggle';

const NAV_LINKS = ['Architecture', 'Story', 'Q&A', 'Stack', 'Academy'] as const;

interface NavbarProps {
  currentView: string;
  setView: (view: 'hero' | 'ingestion' | 'workspace' | 'story' | 'academy' | 'architecture') => void;
  isDark: boolean;
  toggleTheme: () => void;
  activeRepoKey?: string;
}

/**
 * Navbar — fixed top bar with the main navigation.
 *
 * Props: `currentView` (to highlight the active link), `setView` (App's URL-synced view setter),
 * `isDark` / `toggleTheme` (theme), `activeRepoKey` (shown as context). It owns only the mobile menu
 * open/closed state. "Academy" opens the Engineering Academy (`view=academy`).
 */
export default function Navbar({
  currentView,
  setView,
  isDark,
  toggleTheme,
  activeRepoKey,
}: NavbarProps) {
  const [menuOpen, setMenuOpen] = useState(false);

  const toggleMenu = () => setMenuOpen((v) => !v);

  // Dynamic layout colors depending on view mode and active theme state
  const isNavColored = currentView === 'workspace' || currentView === 'story' || currentView === 'academy' || currentView === 'architecture';
  const textColor = isNavColored ? 'var(--text-primary)' : isDark ? '#ffffff' : '#09090b';

  return (
    <>
      {/* Inject responsive media queries for bulletproof display layout controls */}
      <style>{`
        @media (max-width: 900px) {
          .desktop-nav {
            display: none !important;
          }
          .desktop-cta {
            display: none !important;
          }
          .mobile-hamburger {
            display: flex !important;
          }
        }
        @media (min-width: 901px) {
          .desktop-nav {
            display: flex !important;
          }
          .desktop-cta {
            display: inline-flex !important;
          }
          .mobile-hamburger {
            display: none !important;
          }
        }
      `}</style>

      {/* ============================================================
          FIXED NAVBAR WITH GLASSMORPHIC FROSTING
          ============================================================ */}
      <nav
        aria-label="Main Navigation"
        style={{
          zIndex:         1000,
          position:       'fixed',
          top:            0,
          left:           0,
          right:          0,
          display:        'flex',
          alignItems:     'center',
          justifyContent: 'space-between',
          paddingLeft:    'clamp(20px, 4vw, 60px)',
          paddingRight:   'clamp(20px, 4vw, 60px)',
          paddingTop:     '12px',
          paddingBottom:  '12px',
          background:     isDark ? 'rgba(9, 9, 11, 0.75)' : 'rgba(255, 255, 255, 0.85)',
          borderBottom:   isDark ? '1px solid rgba(255, 255, 255, 0.08)' : '1px solid rgba(0, 0, 0, 0.08)',
          backdropFilter: 'blur(16px)',
          transition:     'all 0.4s cubic-bezier(0.4, 0, 0.2, 1)',
        }}
      >
        {/* ── Logo + Breadcrumbs ── */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <div 
            style={{ display: 'flex', alignItems: 'center', gap: '6px', cursor: 'pointer', transition: 'opacity 0.2s ease' }} 
            onClick={() => setView('hero')}
            onMouseEnter={(e) => (e.currentTarget.style.opacity = '0.8')}
            onMouseLeave={(e) => (e.currentTarget.style.opacity = '1')}
            tabIndex={0}
            role="button"
            aria-label="CodeAutopsy Home"
          >
            <span
              style={{
                fontFamily:    'var(--font-heading)',
                fontSize:      '18px',
                letterSpacing: '-0.03em',
                fontWeight:    800,
                color:         textColor,
              }}
            >
              CodeAutopsy<span style={{ color: '#3B82F6' }}>.</span>
            </span>
          </div>

          {/* Breadcrumb Context (when viewing Workspace or Story) */}
          {isNavColored && activeRepoKey && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '13px', color: 'var(--text-secondary)' }}>
              <span>/</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontWeight: 500, color: 'var(--text-primary)' }}>
                {activeRepoKey.replace('__', '/')}
              </span>
            </div>
          )}
        </div>

        {/* ── Desktop segmented glass nav dock (centered) ── */}
        <div
          className="desktop-nav"
          role="menubar"
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '4px',
            background: isDark ? 'rgba(255, 255, 255, 0.04)' : 'rgba(0, 0, 0, 0.04)',
            border: isDark ? '1px solid rgba(255, 255, 255, 0.08)' : '1px solid rgba(0, 0, 0, 0.08)',
            padding: '4px',
            borderRadius: '9999px',
            transition: 'all 0.3s cubic-bezier(0.4, 0, 0.2, 1)',
          }}
        >
          {NAV_LINKS.map((link) => {
            const isActive = (link === 'Architecture' && currentView === 'architecture') || (link === 'Q&A' && currentView === 'workspace') || (link === 'Story' && currentView === 'story') || (link === 'Academy' && currentView === 'academy');
            return (
              <a
                key={link}
                href={`#${link.toLowerCase()}`}
                role="menuitem"
                aria-current={isActive ? 'page' : undefined}
                onClick={(e) => {
                  e.preventDefault();
                  if (link === 'Academy') {
                    setView('academy');
                  } else if (link === 'Story') {
                    setView('story');
                  } else if (link === 'Architecture') {
                    setView('architecture');
                  } else if (link === 'Q&A') {
                    setView('workspace');
                  } else {
                    setView('hero');
                  }
                }}
                style={{
                  color: textColor,
                  textDecoration: 'none',
                  fontSize: '13px',
                  fontWeight: isActive ? 600 : 500,
                  letterSpacing: '-0.01em',
                  padding: '6px 16px',
                  borderRadius: '9999px',
                  background: isActive ? (isDark ? 'rgba(255, 255, 255, 0.15)' : 'rgba(0, 0, 0, 0.10)') : 'transparent',
                  transition: 'all 0.25s cubic-bezier(0.4, 0, 0.2, 1)',
                  opacity: isActive ? 1 : 0.75,
                  cursor: 'pointer',
                }}
                onMouseEnter={(e) => {
                  if (!isActive) {
                    e.currentTarget.style.background = isDark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(0, 0, 0, 0.06)';
                    e.currentTarget.style.opacity = '1';
                  }
                }}
                onMouseLeave={(e) => {
                  if (!isActive) {
                    e.currentTarget.style.background = 'transparent';
                    e.currentTarget.style.opacity = '0.75';
                  }
                }}
              >
                {link}
              </a>
            );
          })}
        </div>

        {/* Right buttons row: Theme Toggles + Command Palette CTA Button */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          {/* Dark / Light Toggle */}
          <ThemeToggle isDark={isDark} toggleTheme={toggleTheme} />

          {/* ⌘K Command Palette Quick Launcher */}
          <button
            onClick={() => {
              const event = new KeyboardEvent('keydown', { key: 'k', metaKey: true });
              window.dispatchEvent(event);
            }}
            className="desktop-cta"
            aria-label="Open Command Palette (⌘K)"
            style={{
              fontSize: '13px',
              fontWeight: 500,
              color: isDark ? '#ffffff' : '#09090b',
              background: isDark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(0, 0, 0, 0.06)',
              border: isDark ? '1px solid rgba(255, 255, 255, 0.12)' : '1px solid rgba(0, 0, 0, 0.12)',
              padding: '6px 14px',
              borderRadius: '9999px',
              cursor: 'pointer',
              display: 'inline-flex',
              alignItems: 'center',
              gap: '8px',
              transition: 'all 0.2s ease',
            }}
            onMouseEnter={(e) => {
              e.currentTarget.style.background = isDark ? 'rgba(255, 255, 255, 0.14)' : 'rgba(0, 0, 0, 0.1)';
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.background = isDark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(0, 0, 0, 0.06)';
            }}
          >
            <span>Search</span>
            <kbd
              style={{
                fontSize: '11px',
                fontFamily: 'var(--font-mono)',
                padding: '2px 5px',
                borderRadius: '4px',
                background: isDark ? 'rgba(255, 255, 255, 0.15)' : 'rgba(0, 0, 0, 0.12)',
                color: isDark ? '#a1a1aa' : '#71717a',
              }}
            >
              ⌘K
            </kbd>
          </button>
        </div>

        {/* ── Mobile hamburger (hidden below 900px breakpoint) ── */}
        <button
          onClick={toggleMenu}
          className="mobile-hamburger"
          aria-label={menuOpen ? 'Close menu' : 'Open menu'}
          style={{
            display:        'none',
            flexDirection:  'column',
            justifyContent: 'center',
            alignItems:     'center',
            gap:            '5px',
            width:          '32px',
            height:         '32px',
            background:     'none',
            border:         'none',
            cursor:         'pointer',
            padding:        0,
          }}
        >
          {/* Top bar */}
          <span
            style={{
              display:         'block',
              width:           '24px',
              height:          '2px',
              backgroundColor: textColor,
              transition:      'transform 300ms ease, opacity 300ms ease',
              transformOrigin: 'center',
              transform:       menuOpen ? 'rotate(45deg) translateY(7px)' : 'none',
            }}
          />
          {/* Middle bar */}
          <span
            style={{
              display:         'block',
              width:           '24px',
              height:          '2px',
              backgroundColor: textColor,
              transition:      'opacity 300ms ease',
              opacity:         menuOpen ? 0 : 1,
            }}
          />
          {/* Bottom bar */}
          <span
            style={{
              display:         'block',
              width:           '24px',
              height:          '2px',
              backgroundColor: textColor,
              transition:      'transform 300ms ease',
              transformOrigin: 'center',
              transform:       menuOpen ? 'rotate(-45deg) translateY(-7px)' : 'none',
            }}
          />
        </button>
      </nav>

      {/* ============================================================
          MOBILE OVERLAY MENU
          ============================================================ */}
      <div
        style={{
          zIndex:         9,
          position:       'fixed',
          inset:          0,
          display:        'flex',
          flexDirection:  'column',
          justifyContent: 'center',
          paddingLeft:    '2rem',
          paddingRight:   '2rem',
          gap:            '2rem',
          background:     isDark ? 'rgba(9,9,11,0.95)' : 'rgba(255,255,255,0.95)',
          backdropFilter: 'blur(12px)',
          opacity:        menuOpen ? 1 : 0,
          pointerEvents:  menuOpen ? 'auto' : 'none',
          transition:     'opacity 300ms ease',
        }}
      >
        {NAV_LINKS.map((link) => (
          <a
            key={link}
            href={`#${link.toLowerCase()}`}
            onClick={(e) => {
              e.preventDefault();
              setMenuOpen(false);
              if (link === 'Academy') {
                setView('academy');
              } else if (link === 'Story') {
                setView('story');
              } else if (link === 'Architecture') {
                setView('architecture');
              }
            }}
            style={{
              fontSize:       '32px',
              fontWeight:     500,
              color:          isDark ? '#fff' : '#000',
              textDecoration: 'none',
              cursor:         'pointer',
            }}
            className="transition-opacity duration-200 hover:opacity-60"
          >
            {link}
          </a>
        ))}
        <a
          href="#try"
          onClick={() => setMenuOpen(false)}
          style={{
            fontSize:          '32px',
            fontWeight:        500,
            color:             isDark ? '#fff' : '#000',
            textDecoration:    'underline',
            textUnderlineOffset: '3px',
          }}
          className="transition-opacity duration-200 hover:opacity-60"
        >
          Try it free
        </a>
      </div>
    </>
  );
}
