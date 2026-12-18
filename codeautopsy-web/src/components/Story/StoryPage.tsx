/**
 * StoryPage — the evidence-backed story of one repository (Phase 5).
 *
 * Seven sections of claims. Every claim carries its label (Documented / Observed in source / Inferred / Not established),
 * its evidence strength, and the result of the claim-support check; its evidence opens in place and links to the exact
 * lines at the analysed commit and to the architecture views. The page says plainly when the story is facts only, was not
 * checked, or describes an older analysis. Nothing is invented in the browser: no demo story, no fallback narrative.
 */
import { useMemo, useState } from 'react';
import { ClaimCard, openView } from './ClaimCard';
import { ParticleField } from './ParticleField';
import type { Fact } from './types';
import { TYPE_HELP, TYPE_LABEL, type ClaimType } from './types';
import { useStoryData } from './useStoryData';
import './story.css';

const STATUS: Record<string, { label: string; tone: string }> = {
  complete: { label: 'Checked', tone: 'ok' },
  partial: { label: 'Partly from facts', tone: 'warn' },
  unverified: { label: 'Not support-checked', tone: 'warn' },
  facts_only: { label: 'Facts only', tone: 'bad' },
};

export function StoryPage({ repoKey }: { repoKey?: string }) {
  const { envelope, loading, error, generating, jobError, generate } = useStoryData(repoKey);
  const [showRejected, setShowRejected] = useState(false);
  const story = envelope?.story ?? null;
  const facts = useMemo(() => Object.fromEntries((story?.facts ?? []).map((f) => [f.id, f])) as Record<string, Fact>, [story]);

  if (loading) return <div className="st-root"><p className="st-center" role="status">Loading the story…</p></div>;
  if (error || !repoKey) {
    return <div className="st-root"><div className="st-center"><h2>The story could not be loaded</h2><p>{error}</p></div></div>;
  }

  const genButton = (label: string, force: boolean) => (
    <button type="button" className="st-primary" disabled={!!generating} onClick={() => generate(force)}>{generating ? `${generating.step} (${generating.percent}%)` : label}</button>
  );

  if (!story) {
    return (
      <div className="st-root">
        <div className="st-center">
          <h2>No evidence-backed story yet</h2>
          <p>{envelope?.legacy ? 'This repository only has a story in the old narrative format. It was not built from evidence and is not shown.' : 'The story is built from the analysis of this repository: facts first, then claims checked against them.'}</p>
          {genButton('Generate the story', true)}
          {jobError && <p className="st-banner bad">{jobError}</p>}
        </div>
      </div>
    );
  }

  const st = STATUS[story.status];
  const g = story.generation;
  const c = story.counts;
  return (
    <div className="st-root">
      <ParticleField />
      <header className="st-hero">
        <p className="st-kicker">Repponator · evidence-backed story</p>
        <h1>{story.repo}</h1>
        <p className="st-sub">
          {story.pinned && story.commit_sha ? <>Analysed at commit <a className="mono" href={`https://github.com/${story.repo}/tree/${story.commit_sha}`} target="_blank" rel="noopener noreferrer">{story.commit_sha.slice(0, 10)}</a></> : <span>Not pinned to a commit</span>}
          {' · '}<span className={`st-status ${st.tone}`}>{st.label}</span>
        </p>
        <dl className="st-counts">
          <div><dt>claims</dt><dd>{c.claims}</dd></div>
          {(['documented', 'observed', 'inferred', 'not_established'] as ClaimType[]).map((t) => <div key={t} title={TYPE_HELP[t]}><dt>{TYPE_LABEL[t].toLowerCase()}</dt><dd>{c[t] ?? 0}</dd></div>)}
          <div title="Claims the model wrote that failed the checks"><dt>rejected</dt><dd>{(c.rejected_layer_a ?? 0) + (c.rejected_layer_b ?? 0)}</dd></div>
        </dl>
        <p className="st-meta">
          {g.mode === 'model' ? `Claims by ${g.model ?? 'the model'} from ${c.facts} analysis facts` : `${c.facts} analysis facts, stated directly`}
          {` · ${g.duration_s.toFixed(1)} s`}{g.prompt_tokens ? ` · ${g.prompt_tokens + (g.completion_tokens ?? 0)} tokens` : ''}{` · prompt v${g.prompt_version}`}
        </p>
        <div className="st-actions">{genButton('Regenerate', true)}</div>
      </header>

      <div className="st-banners">
        {!envelope!.is_current && <div className="st-banner bad" role="alert"><strong>This story describes an older analysis.</strong> {envelope!.stale_reasons.join(' ')} Regenerate it before relying on it.</div>}
        {story.status !== 'complete' && <div className={`st-banner ${st.tone}`}>{story.status_detail}</div>}
        {story.status === 'complete' && <div className="st-banner ok">{story.status_detail}</div>}
        {jobError && <div className="st-banner bad">Last generation: {jobError}</div>}
      </div>

      <aside className="st-legend" aria-label="How to read this page">
        {(['documented', 'observed', 'inferred', 'not_established'] as ClaimType[]).map((t) => <p key={t}><span className={`st-type t-${t}`}>{TYPE_LABEL[t]}</span> {TYPE_HELP[t]}</p>)}
        <p className="st-muted">Evidence strength says how direct the evidence is, not how likely the claim is. The support check is a second model reading the facts: a filter, not a proof.</p>
      </aside>

      <nav className="st-toc" aria-label="Sections">{story.sections.map((s) => <a key={s.id} href={`#st-${s.id}`}><span>{s.number}</span>{s.title}</a>)}</nav>

      <main className="st-sections">
        {story.sections.map((s) => (
          <section key={s.id} id={`st-${s.id}`} className="st-section">
            <header>
              <span className="st-num">{s.number}</span>
              <div><h2>{s.title}</h2><p className="st-purpose">{s.purpose}</p></div>
            </header>
            {s.links.length > 0 && <div className="st-views">{s.links.map((v, i) => <button key={i} type="button" onClick={() => openView(repoKey, v)}>Open {v.label} →</button>)}</div>}
            {s.note && <p className="st-note">{s.note}</p>}
            <div className="st-claims">{s.claims.map((cl) => <ClaimCard key={cl.claim_id} claim={cl} facts={facts} refs={story.references} repoKey={repoKey} pinned={story.pinned} />)}</div>
          </section>
        ))}
      </main>

      {story.rejected.length > 0 && (
        <section className="st-rejected">
          <button type="button" aria-expanded={showRejected} onClick={() => setShowRejected(!showRejected)}>{showRejected ? 'Hide' : 'Show'} the {story.rejected.length} claims that were rejected</button>
          {showRejected && (
            <ul>{story.rejected.map((r, i) => <li key={i}><p>“{r.text}”</p><p className="st-muted">{r.layer === 'A' ? 'Deterministic check' : 'Support check'}: {r.reasons.join('; ')}</p></li>)}</ul>
          )}
        </section>
      )}

      {envelope!.history.length > 1 && (
        <details className="st-history"><summary>Earlier generations ({envelope!.history.length})</summary>
          <ul>{envelope!.history.map((h, i) => <li key={i} className="mono">{h.generated_at} · {h.status} · {h.model ?? 'no model'} · blueprint {h.blueprint_hash} · prompt v{h.prompt_version}</li>)}</ul>
        </details>
      )}
    </div>
  );
}
