/**
 * StoryPage — the Repponator report of one repository (Phase 5): one reading column with its contents beside it.
 *
 * Seven sections of claims. Every claim carries its label (Documented / Observed in source / Inferred / Not established),
 * its evidence strength, and the result of the claim-support check; its evidence opens in place and links to the exact
 * lines at the analysed commit and to the architecture views. The page says plainly when the story is facts only, was not
 * checked, or describes an older analysis. Nothing is invented in the browser: no demo story, no fallback narrative.
 */
import { useEffect, useMemo, useState } from 'react';
import { ClaimCard } from './ClaimCard';
import { openView } from './openView';
import type { Fact, Section } from './types';
import { TYPE_HELP, TYPE_LABEL, type ClaimType } from './types';
import { useStoryData } from './useStoryData';
import './story.css';

const STATUS: Record<string, { label: string; tone: string }> = {
  complete: { label: 'Checked', tone: 'ok' },
  partial: { label: 'Checked, some content left out', tone: 'ok' },
  unverified: { label: 'Not support-checked', tone: 'warn' },
  facts_only: { label: 'Facts only', tone: 'bad' },
};

export function StoryPage({ repoKey }: { repoKey?: string }) {
  const { envelope, loading, error, generating, jobError, generate, reload } = useStoryData(repoKey);
  const [showRejected, setShowRejected] = useState(false);
  const story = envelope?.story ?? null;
  const facts = useMemo(() => Object.fromEntries((story?.facts ?? []).map((f) => [f.id, f])) as Record<string, Fact>, [story]);

  if (loading) return <div className="st-root"><p className="st-center" role="status">Loading the report…</p></div>;
  if (error || !repoKey) {
    return <div className="st-root"><div className="st-center" role="alert"><h1>The report could not be loaded</h1><p>{error}</p><button type="button" className="pd-button" onClick={reload}>Try again</button></div></div>;
  }

  const genButton = (label: string, primary = false) => (
    <div className="st-generate">
      <button type="button" className={`pd-button ${primary ? 'primary' : ''}`} disabled={!!generating} onClick={() => generate(true)}>{generating ? 'Writing the report…' : label}</button>
      {generating && <span className="pd-status run" role="status">{generating.step}</span>}
    </div>
  );

  if (!story) {
    return (
      <div className="st-root">
        <div className="st-center">
          <h1>No report yet</h1>
          <p>{envelope?.legacy ? 'This repository only has a report in the old narrative format. It was not built from evidence and is not shown.' : 'The report is built from the analysis of this repository: facts first, then claims checked against them.'}</p>
          {genButton('Write the report', true)}
          {jobError && <p className="pd-note error" role="alert">{jobError}</p>}
        </div>
      </div>
    );
  }

  const st = STATUS[story.status];
  const g = story.generation;
  const c = story.counts;
  const rejected = (c.rejected_layer_a ?? 0) + (c.rejected_layer_b ?? 0);
  return (
    <div className="st-root st-report">
      <header className="st-hero">
        <h1>{story.repo}</h1>
        <p className="st-sub">
          Detailed report{' · '}
          {story.pinned && story.commit_sha ? <>commit <a className="mono" href={`https://github.com/${story.repo}/tree/${story.commit_sha}`} target="_blank" rel="noopener noreferrer">{story.commit_sha.slice(0, 10)}</a></> : 'not pinned to a commit'}
          {' · '}<span className={`st-status ${st.tone}`}>{st.label}</span>
        </p>

        {g.fixture && <p className="pd-note error" role="alert"><strong>Development fixture.</strong> A scripted test stand-in wrote these claims, not a language model. They say nothing about real model quality.</p>}
        {!envelope!.is_current && <p className="pd-note error" role="alert"><strong>This report describes an older analysis.</strong> {envelope!.stale_reasons.join(' ')} Write it again before relying on it.</p>}
        {story.status === 'partial' ? (
          <p className="st-summary">
            <strong>{c.claims} statements below are backed by the analysis.</strong>{' '}
            {c.model_claims ?? 0} were written by the model and passed every check; {c.fact_claims === 1 ? '1 is a fact' : `${c.fact_claims ?? 0} are facts`} stated directly.{' '}
            {rejected > 0 && <>{rejected} other model sentences were left out because the facts did not support them. </>}
            This is static analysis: nothing was run.
          </p>
        ) : <p className={st.tone === 'ok' ? 'st-summary' : `pd-note ${st.tone === 'bad' ? 'error' : ''}`}>{story.status_detail}</p>}
        <p className="st-counts">{TYPES.filter((t) => c[t]).map((t) => <span key={t} title={TYPE_HELP[t]}><b>{c[t]}</b> <span className={`st-type t-${t}`}>{TYPE_LABEL[t].toLowerCase()}</span></span>)}</p>
        {jobError && <p className="pd-note error" role="alert">Last attempt: {jobError}</p>}

        <details className="st-method">
          <summary>How to read this report</summary>
          <dl>{TYPES.map((t) => <div key={t}><dt className={`st-type t-${t}`}>{TYPE_LABEL[t]}</dt><dd>{TYPE_HELP[t]}</dd></div>)}</dl>
          <p>Evidence strength says how direct the evidence is, not how likely the statement is. The support check is a second model reading the facts: a filter, not a proof.</p>
          <p>{g.mode === 'model' ? `Written by ${g.model ?? 'the model'} from ${c.facts} analysis facts` : `${c.facts} analysis facts, stated directly`}{` in ${g.duration_s.toFixed(0)} s`}{g.prompt_tokens ? `, ${g.prompt_tokens + (g.completion_tokens ?? 0)} tokens` : ''}{`, prompt v${g.prompt_version}.`}</p>
        </details>
      </header>

      <Contents sections={story.sections} />

      <div className="st-sections">
        {story.sections.map((s) => (
          <section key={s.id} id={`st-${s.id}`} className="st-section" aria-labelledby={`st-h-${s.id}`}>
            <h2 id={`st-h-${s.id}`}><span className="st-num">{s.number}</span>{s.title}</h2>
            <p className="st-purpose">{s.purpose.charAt(0).toUpperCase() + s.purpose.slice(1)}</p>
            {s.note && <p className="pd-note">{s.note}</p>}
            <div className="st-claims">{s.claims.map((cl) => <ClaimCard key={cl.claim_id} claim={cl} facts={facts} refs={story.references} repoKey={repoKey} pinned={story.pinned} />)}</div>
            {s.links.length > 0 && <p className="st-views">{s.links.map((v, i) => <button key={i} type="button" className="pd-link" onClick={() => openView(repoKey, v)}>Open {v.label}</button>)}</p>}
          </section>
        ))}

        <footer className="st-end">
          {story.rejected.length > 0 && (
            <section className="st-rejected">
              <button type="button" className="pd-link" aria-expanded={showRejected} onClick={() => setShowRejected(!showRejected)}>{showRejected ? 'Hide' : 'Show'} the {story.rejected.length} statements that were rejected</button>
              {showRejected && (
                <ul>{story.rejected.map((r, i) => <li key={i}><p>“{r.text}”</p><p className="st-muted">{r.layer === 'A' ? 'Deterministic check' : 'Support check'}: {r.reasons.join('; ')}</p></li>)}</ul>
              )}
            </section>
          )}
          {envelope!.history.length > 1 && (
            <details className="st-history"><summary>Earlier versions ({envelope!.history.length})</summary>
              <ul>{envelope!.history.map((h, i) => <li key={i} className="mono">{h.generated_at} · {h.status} · {h.model ?? 'no model'} · blueprint {h.blueprint_hash} · prompt v{h.prompt_version}</li>)}</ul>
            </details>
          )}
          {genButton('Write the report again')}
        </footer>
      </div>
    </div>
  );
}

const TYPES: ClaimType[] = ['documented', 'observed', 'inferred', 'not_established'];

/** The sections, beside the text on wide screens and folded above it on narrow ones; marks the one being read. */
function Contents({ sections }: { sections: Section[] }) {
  const [reading, setReading] = useState(sections[0]?.id ?? '');
  useEffect(() => {
    const seen = new IntersectionObserver((entries) => {
      const first = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (first) setReading(first.target.id.slice(3));
    }, { rootMargin: '-72px 0px -70% 0px' });
    sections.forEach((s) => { const el = document.getElementById(`st-${s.id}`); if (el) seen.observe(el); });
    return () => seen.disconnect();
  }, [sections]);
  const go = (e: React.MouseEvent, id: string) => {
    e.preventDefault();
    (e.currentTarget.closest('details') as HTMLDetailsElement | null)?.removeAttribute('open');
    document.getElementById(`st-${id}`)?.scrollIntoView();
  };
  const list = <ol>{sections.map((s) => <li key={s.id}><a href={`#st-${s.id}`} aria-current={reading === s.id ? 'true' : undefined} onClick={(e) => go(e, s.id)}><span>{s.number}</span>{s.title}</a></li>)}</ol>;
  return (
    <nav className="st-toc" aria-label="Contents">
      <div className="st-toc-wide">{list}</div>
      <details className="st-toc-narrow"><summary>Contents</summary>{list}</details>
    </nav>
  );
}
