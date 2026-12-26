/**
 * academy/AcademyApp.tsx — the Engineering Academy shell.
 *
 * Responsibilities:
 *  - routing: the open page lives in the URL as `?view=academy&page=<slug>`
 *    (same query-param scheme the rest of the app uses), with back/forward support;
 *  - layout: sidebar (pages in four groups), page body, per-page table of contents;
 *  - search: client-side over the static page content (no network, works offline);
 *  - prev/next navigation between phases.
 *
 * State: `slug` (current page), `query` (search text), `menuOpen` (mobile sidebar),
 * `activeId` (which heading the TOC highlights). There is no API interaction.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import './academy.css';
import { GROUPS, PAGES, PAGE_BY_SLUG, search, DEFAULT_SLUG } from './registry';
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
          <strong>{p.nav}</strong>
          <span className={`ac-badge ${p.status}`}>{p.status === 'implemented' ? 'Implemented' : 'Planned, not implemented'}</span>
          <span className="ac-road-sum">{p.summary}</span>
          <span className="ac-road-req">{p.requires.length ? `Read first: ${p.requires.map((r) => PAGE_BY_SLUG.get(r)?.nav ?? r).join(', ')}` : 'No prerequisites'}</span>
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

  const current = useRef<HTMLButtonElement>(null);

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

  // a deep link can name a page far down the list
  useEffect(() => {
    const button = current.current, bar = button?.closest<HTMLElement>('.ac-sidebar');
    if (button && bar && (button.offsetTop < bar.scrollTop || button.offsetTop > bar.scrollTop + bar.clientHeight - 60)) bar.scrollTop = button.offsetTop - bar.clientHeight / 2;
  }, [page.slug]);

  const results = useMemo(() => (query.trim().length >= 2 ? search(query) : []), [query]);

  return (
    <div className="ac-root">
      <button type="button" className="ac-menu-btn" onClick={() => setMenuOpen((v) => !v)} aria-expanded={menuOpen} aria-controls="ac-sidebar">
        {menuOpen ? 'Close contents' : `Academy contents: ${page.nav}`}
      </button>

      <aside id="ac-sidebar" className={`ac-sidebar ${menuOpen ? 'open' : ''}`} aria-label="Academy navigation">
        <p className="ac-brand">Engineering Academy</p>
        <input
          className="ac-search" type="search" placeholder="Search the Academy" value={query}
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
            {GROUPS.map((g) => (
              <section key={g.title} aria-label={g.title}>
                <h2>{g.title}</h2>
                <ul className="ac-nav">
                  {g.pages.map((p) => (
                    <li key={p.slug}>
                      <button type="button" ref={p.slug === page.slug ? current : undefined} className={p.slug === page.slug ? 'active' : ''} onClick={() => open(p.slug)} aria-current={p.slug === page.slug ? 'page' : undefined}>{p.nav}</button>
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </nav>
        )}
      </aside>

      <div className="ac-main">
        <article className="ac-article">
          <header className="ac-header">
            <h1>{page.title}</h1>
            <p className="ac-summary">{page.summary}</p>
            <p className="ac-synced"><span className={`ac-badge ${page.status}`}>{page.status === 'implemented' ? 'Implemented' : 'Planned, not implemented yet'}</span>{page.syncedWith && ` · Content verified against the code on ${page.syncedWith}`}</p>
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
                  onClick={(e) => { e.preventDefault(); document.getElementById(h.id)?.scrollIntoView(); }}>{h.text}</a></li>
              ))}
            </ul>
          </aside>
        )}
      </div>
    </div>
  );
}
