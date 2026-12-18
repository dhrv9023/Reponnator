import React, { useState, useEffect } from 'react';

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
  onSelectView: (view: 'hero' | 'ingestion' | 'workspace' | 'story' | 'academy' | 'architecture') => void;
  onSelectRepo: (repoKey: string) => void;
  currentRepo: string;
}

const POPULAR_REPOS = [
  { name: 'karpathy / nanoGPT', key: 'karpathy__nanogpt', desc: 'Minimal GPT training repository' },
  { name: 'pallets / flask', key: 'pallets__flask', desc: 'Python WSGI web framework' },
  { name: 'fastapi / fastapi', key: 'fastapi__fastapi', desc: 'High performance Python API framework' },
  { name: 'expressjs / express', key: 'expressjs__express', desc: 'Node.js web framework' },
];

export const CommandPalette: React.FC<CommandPaletteProps> = ({
  isOpen,
  onClose,
  onSelectView,
  onSelectRepo,
  currentRepo,
}) => {
  const [query, setQuery] = useState('');

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && isOpen) {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const filteredRepos = POPULAR_REPOS.filter(
    (r) => r.name.toLowerCase().includes(query.toLowerCase()) || r.desc.toLowerCase().includes(query.toLowerCase())
  );

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 9999,
        background: 'rgba(0, 0, 0, 0.65)',
        backdropFilter: 'blur(8px)',
        display: 'flex',
        alignItems: 'flex-start',
        justifyContent: 'center',
        paddingTop: '15vh',
      }}
      onClick={onClose}
    >
      <div
        className="modal-animate"
        style={{
          width: '100%',
          maxWidth: '600px',
          background: 'var(--bg-primary)',
          border: '1px solid var(--border-color)',
          borderRadius: '16px',
          boxShadow: '0 25px 50px -12px rgba(0, 0, 0, 0.5)',
          overflow: 'hidden',
          color: 'var(--text-primary)',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Search Header */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            padding: '16px 20px',
            borderBottom: '1px solid var(--border-color)',
            gap: '12px',
          }}
        >
          <span style={{ fontSize: '18px', opacity: 0.6 }}>🔍</span>
          <input
            type="text"
            placeholder="Type a command or search repositories... (ESC to close)"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            autoFocus
            style={{
              flex: 1,
              background: 'transparent',
              border: 'none',
              outline: 'none',
              fontSize: '15px',
              color: 'var(--text-primary)',
              fontFamily: 'var(--font-body)',
            }}
          />
          <kbd
            style={{
              fontSize: '11px',
              fontFamily: 'var(--font-mono)',
              padding: '3px 6px',
              borderRadius: '4px',
              background: 'var(--bg-secondary)',
              border: '1px solid var(--border-color)',
              color: 'var(--text-secondary)',
            }}
          >
            ESC
          </kbd>
        </div>

        {/* Command List */}
        <div style={{ maxHeight: '360px', overflowY: 'auto', padding: '8px' }}>
          {/* Quick Views */}
          <div style={{ padding: '8px 12px', fontSize: '11px', fontWeight: 600, color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
            Navigation Views
          </div>
          <div
            onClick={() => { onSelectView('architecture'); onClose(); }}
            style={{
              padding: '10px 12px',
              borderRadius: '8px',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              fontSize: '14px',
              transition: 'background 0.15s ease',
            }}
            onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--bg-secondary)')}
            onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <span>📊</span>
              <span>Open Architecture</span>
            </div>
            <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>Components, flows, deployment</span>
          </div>

          <div
            onClick={() => { onSelectView('story'); onClose(); }}
            style={{
              padding: '10px 12px',
              borderRadius: '8px',
              cursor: 'pointer',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              fontSize: '14px',
              transition: 'background 0.15s ease',
            }}
            onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--bg-secondary)')}
            onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <span>📖</span>
              <span>Open AI Autopsy Story</span>
            </div>
            <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>Read Narrative</span>
          </div>

          {/* Repositories Section */}
          <div style={{ padding: '16px 12px 8px', fontSize: '11px', fontWeight: 600, color: 'var(--text-secondary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
            Switch Repository
          </div>

          {filteredRepos.map((repo) => {
            const isCurrent = repo.key === currentRepo;
            return (
              <div
                key={repo.key}
                onClick={() => {
                  onSelectRepo(repo.key);        // also opens its architecture
                  onClose();
                }}
                style={{
                  padding: '10px 12px',
                  borderRadius: '8px',
                  cursor: 'pointer',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  fontSize: '14px',
                  background: isCurrent ? 'var(--accent-glow)' : 'transparent',
                  transition: 'background 0.15s ease',
                }}
                onMouseEnter={(e) => {
                  if (!isCurrent) e.currentTarget.style.background = 'var(--bg-secondary)';
                }}
                onMouseLeave={(e) => {
                  if (!isCurrent) e.currentTarget.style.background = 'transparent';
                }}
              >
                <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                  <span style={{ fontWeight: isCurrent ? 600 : 400, color: isCurrent ? 'var(--accent-color)' : 'var(--text-primary)' }}>
                    {repo.name} {isCurrent && '✓'}
                  </span>
                  <span style={{ fontSize: '12px', color: 'var(--text-secondary)' }}>{repo.desc}</span>
                </div>
                <span style={{ fontSize: '11px', fontFamily: 'var(--font-mono)', padding: '2px 6px', borderRadius: '4px', background: 'var(--bg-secondary)', color: 'var(--text-secondary)' }}>
                  Load
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
