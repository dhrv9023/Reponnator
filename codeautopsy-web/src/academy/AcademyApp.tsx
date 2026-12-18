/**
 * academy/AcademyApp.tsx — the Engineering Academy shell.
 *
 * Responsibilities:
 *  - routing: the open page lives in the URL as `?view=academy&page=<slug>`
 *    (same query-param scheme the rest of the app uses), with back/forward support;
 *  - layout: sidebar (phase navigation + progress), page body, per-page table of contents;
 *  - search: client-side over the static page content (no network, works offline);
 *  - prev/next navigation between phases.
 *
 * State: `slug` (current page), `query` (search text), `menuOpen` (mobile sidebar),
 * `activeId` (which heading the TOC highlights). There is no API interaction.
 */
import { useCallback, useEffect, useMemo, useState } from 'react';
import './academy.css';
import { PAGES, PAGE_BY_SLUG, search, DEFAULT_SLUG } from './registry';
import { BlockView } from './blocks';
import type { Page } from './types';

const PARAM = 'page';

function readSlug(): string {
  const s = new URLSearchParams(window.location.search).get(PARAM);
  return s && PAGE_BY_SLUG.has(s) ? s : DEFAULT_SLUG;
}

function Roadmap({ onOpen }: { onOpen: (slug: string) => void }) {
  return (
    <div className="ac-roadmap">
      {PAGES.filter((p) => p.slug !== 'roadmap').map((p) => (
        <button key={p.slug} type="button" className={`ac-road-row ${p.status}`} onClick={() => onOpen(p.slug)}>
          <span className={`ac-badge ${p.status}`}>{p.status === 'implemented' ? 'Implemented' : 'Planned — not implemented'}</span>
          <strong>{p.nav}</strong>
          <span className="ac-road-sum">{p.summary}</span>
          <span className="ac-road-req">{p.requires.length ? `needs: ${p.requires.map((r) => PAGE_BY_SLUG.get(r)?.nav ?? r).join(', ')}` : 'no prerequisites'}</span>
        </button>
      ))}
    </div>
  );
}

export default function AcademyApp() {
  const [slug, setSlug] = useState<string>(readSlug);
  const [query, setQuery] = useState('');
  const [menuOpen, setMenuOpen] = useState(false);
  const [activeId, setActiveId] = useState<string>('');

  const page: Page = PAGE_BY_SLUG.get(slug) ?? PAGE_BY_SLUG.get(DEFAULT_SLUG)!;
  const index = PAGES.findIndex((p) => p.slug === page.slug);
  const prev = index > 0 ? PAGES[index - 1] : null;
  const next = index < PAGES.length - 1 ? PAGES[index + 1] : null;
  const doneCount = PAGES.filter((p) => p.status === 'implemented' && /^phase-/.test(p.slug)).length;
  const phaseCount = PAGES.filter((p) => /^phase-/.test(p.slug)).length;

  const open = useCallback((target: string) => {
    const params = new URLSearchParams(window.location.search);
    params.set('view', 'academy');
    params.set(PARAM, target);
    window.history.pushState({ view: 'academy', page: target }, '', `${window.location.pathname}?${params.toString()}`);
    setSlug(target);
    setQuery('');
    setMenuOpen(false);
    window.scrollTo({ top: 0 });
  }, []);

  // Back/forward: keep the page in sync with the URL.
  useEffect(() => {
    const onPop = () => setSlug(readSlug());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  useEffect(() => { document.title = `${page.title} · CodeAutopsy Academy`; }, [page.title]);

  const headings = useMemo(() => page.blocks.flatMap((b) => (b.t === 'h2' ? [{ id: b.id, text: b.text }] : [])), [page]);

  // Highlight the table-of-contents entry for the section currently in view.
  useEffect(() => {
    if (!headings.length) return;
    const obs = new IntersectionObserver(
      (entries) => {
        const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
        if (visible[0]) setActiveId(visible[0].target.id);
      },
      { rootMargin: '-80px 0px -65% 0px' },
    );
    headings.forEach((h) => { const el = document.getElementById(h.id); if (el) obs.observe(el); });
    return () => obs.disconnect();
  }, [headings]);

  const results = useMemo(() => (query.trim().length >= 2 ? search(query) : []), [query]);

  return (
    <div className="ac-root">
      <button type="button" className="ac-menu-btn" onClick={() => setMenuOpen((v) => !v)} aria-expanded={menuOpen} aria-controls="ac-sidebar">
        {menuOpen ? 'Close' : 'Academy menu'}
      </button>

      <aside id="ac-sidebar" className={`ac-sidebar ${menuOpen ? 'open' : ''}`} aria-label="Academy navigation">
        <div className="ac-brand">Engineering Academy</div>
        <div className="ac-progress" title="Phases whose pages describe real, implemented code">
          <div className="ac-progress-bar"><span style={{ width: `${(doneCount / phaseCount) * 100}%` }} /></div>
          <small>{doneCount} of {phaseCount} phases implemented</small>
        </div>
        <input
          className="ac-search" type="search" placeholder="Search docs…" value={query}
          onChange={(e) => setQuery(e.target.value)} aria-label="Search the Academy"
        />
        {results.length > 0 ? (
          <ul className="ac-results" aria-label="Search results">
            {results.map((r) => (
              <li key={`${r.slug}-${r.id}`}>
                <button type="button" onClick={() => { open(r.slug); if (r.id) window.setTimeout(() => document.getElementById(r.id)?.scrollIntoView(), 50); }}>
                  <strong>{r.pageNav}</strong>{r.heading && <em> › {r.heading}</em>}
                  <span>{r.snippet}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : query.trim().length >= 2 ? (
          <p className="ac-noresults">No matches for “{query}”.</p>
        ) : (
          <nav>
            <ul className="ac-nav">
              {PAGES.map((p) => (
                <li key={p.slug}>
                  <button type="button" className={p.slug === page.slug ? 'active' : ''} onClick={() => open(p.slug)} aria-current={p.slug === page.slug ? 'page' : undefined}>
                    <span className={`ac-dot ${p.status}`} aria-hidden="true" />
                    {p.nav}
                    {p.status === 'planned' && <small>planned</small>}
                  </button>
                </li>
              ))}
            </ul>
          </nav>
        )}
      </aside>

      <main className="ac-main">
        <article className="ac-article">
          <header className="ac-header">
            <span className={`ac-badge ${page.status}`}>{page.status === 'implemented' ? 'Implemented' : 'Planned — not implemented yet'}</span>
            <h1>{page.title}</h1>
            <p className="ac-summary">{page.summary}</p>
            {page.syncedWith && <p className="ac-synced">Content verified against the code on {page.syncedWith}.</p>}
          </header>
          {page.blocks.map((b, i) => <BlockView key={`${page.slug}-${i}`} b={b} roadmap={<Roadmap onOpen={open} />} />)}
          <nav className="ac-pager" aria-label="Previous and next page">
            {prev ? <button type="button" onClick={() => open(prev.slug)}>← {prev.nav}</button> : <span />}
            {next ? <button type="button" onClick={() => open(next.slug)}>{next.nav} →</button> : <span />}
          </nav>
        </article>
        {headings.length > 1 && (
          <aside className="ac-toc" aria-label="On this page">
            <div>On this page</div>
            <ul>
              {headings.map((h) => (
                <li key={h.id}><a href={`#${h.id}`} className={activeId === h.id ? 'active' : ''}
                  onClick={(e) => { e.preventDefault(); document.getElementById(h.id)?.scrollIntoView({ behavior: 'smooth' }); }}>{h.text}</a></li>
              ))}
            </ul>
          </aside>
        )}
      </main>
    </div>
  );
}
