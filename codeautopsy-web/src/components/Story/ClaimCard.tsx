/**
 * ClaimCard — one claim, its label, its evidence strength and, on demand, everything it rests on:
 * the facts it cites, their references (file and lines at the analysed commit, README quotes, analysis totals),
 * the source lines themselves, and the architecture views where the entities are drawn.
 */
import { useState } from 'react';
import { apiClient } from '../../api/client';
import type { Excerpt } from '../../architecture/types';
import { STRENGTH_LABEL, SUPPORT_LABEL, TYPE_HELP, TYPE_LABEL, type Claim, type Fact, type Reference, type ViewRef } from './types';

const VIEW_NAME: Record<ViewRef['view'], string> = { components: 'Components', context: 'Context', flow: 'Request flow', deployment: 'Deployment' };
const FACT_KIND: Record<Fact['kind'], string> = { documented: 'documented', observed: 'observed', discrepancy: 'documentation vs code', gap: 'not established' };

/** Open an architecture view inside the app (the browser's back button returns to the story). */
export function openView(repoKey: string, v: ViewRef) {
  const p = new URLSearchParams({ view: 'architecture', repo: repoKey, arch: v.view });
  if (v.entry) p.set('entry', v.entry);
  if (v.node) p.set('node', v.node);
  v.expanded.forEach((e) => p.append('expanded', e));
  const state = { view: 'architecture', repo: repoKey };
  // the story may be the page the user landed on, whose history entry has no state: give it one so "Back" returns here
  window.history.replaceState({ ...(window.history.state ?? {}), view: 'story', repo: repoKey }, '');
  window.history.pushState(state, '', `${window.location.pathname}?${p}`);
  window.dispatchEvent(new PopStateEvent('popstate', { state }));
}

function where(r: Reference): string {
  if (!r.file) return r.label;
  if (!r.start_line) return r.file;
  return `${r.file}:${r.start_line}${r.end_line && r.end_line !== r.start_line ? `–${r.end_line}` : ''}`;
}

function strengthOf(c: number | null): string {
  if (c === null) return '';
  return c >= 0.85 ? 'strong' : c >= 0.6 ? 'moderate' : 'limited';
}

function ReferenceRow({ r, repoKey, pinned }: { r: Reference; repoKey: string; pinned: boolean }) {
  const [excerpt, setExcerpt] = useState<Excerpt | null>(null);
  const [state, setState] = useState<'idle' | 'loading' | 'error'>('idle');
  const canShow = r.kind === 'evidence' && !!r.file && !!r.start_line;

  const show = async () => {
    if (excerpt) { setExcerpt(null); return; }
    setState('loading');
    try { setExcerpt(await apiClient.getArchitectureSource(repoKey, r.id)); setState('idle'); } catch { setState('error'); }
  };

  return (
    <li className="st-ref">
      <div className="st-ref-head">
        <span className={`st-ref-kind k-${r.kind}`}>{r.kind === 'doc' ? 'documentation' : r.kind === 'analysis' ? 'analysis total' : r.provenance?.replace('_', ' ') ?? 'evidence'}</span>
        <span className="mono st-ref-where">{where(r)}</span>
        {r.kind === 'evidence' && r.confidence !== null && <span className="st-ref-conf" title="How direct this piece of evidence is (a rule's confidence), not a probability">{strengthOf(r.confidence)} · {r.label}</span>}
      </div>
      {r.kind === 'doc' && r.quote && <blockquote className="st-quote">{r.quote}</blockquote>}
      {r.kind === 'analysis' && r.quote && <details className="st-analysis"><summary>{r.label}</summary><pre>{r.quote}</pre></details>}
      <div className="st-ref-actions">
        {r.source_url ? <a href={r.source_url} target="_blank" rel="noopener noreferrer">Open at the analysed commit ↗</a> : (r.file && <span className="st-muted">{pinned ? 'no source link' : 'not pinned to a commit: no exact source link'}</span>)}
        {canShow && <button type="button" onClick={show}>{excerpt ? 'Hide lines' : state === 'loading' ? 'Loading…' : 'Show lines'}</button>}
        {state === 'error' && <span className="st-muted">the lines could not be loaded</span>}
      </div>
      {excerpt && (
        <pre className="st-code" aria-label={`${where(r)} source`}>
          {excerpt.lines.map((l, i) => {
            const n = excerpt.first_line + i;
            const hit = r.start_line !== null && n >= r.start_line && n <= (r.end_line ?? r.start_line);
            return <span key={n} className={hit ? 'hit' : ''}><i>{n}</i>{l}{'\n'}</span>;
          })}
        </pre>
      )}
    </li>
  );
}

export function ClaimCard({ claim, facts, refs, repoKey, pinned }: { claim: Claim; facts: Record<string, Fact>; refs: Record<string, Reference>; repoKey: string; pinned: boolean }) {
  const [open, setOpen] = useState(false);
  const cited = claim.fact_ids.map((f) => facts[f]).filter(Boolean);
  return (
    <article className={`st-claim t-${claim.claim_type}`}>
      <div className="st-claim-tags">
        <span className={`st-type t-${claim.claim_type}`} title={TYPE_HELP[claim.claim_type]}>{TYPE_LABEL[claim.claim_type]}</span>
        <span className={`st-strength s-${claim.strength}`} title="Evidence strength: how direct the cited evidence is. It is not a probability that the claim is true.">{STRENGTH_LABEL[claim.strength]}</span>
        {claim.origin === 'fact' ? <span className="st-tag" title="Stated directly from an analysis fact; no model wrote this sentence">stated from a fact</span>
          : <span className={`st-tag c-${claim.check.layer_b}`} title="A second model call judged whether the cited facts support the claim. It is a filter, not a proof.">{SUPPORT_LABEL[claim.check.layer_b]}</span>}
      </div>
      <p className="st-claim-text">{claim.text}</p>
      <button type="button" className="st-evidence-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        {open ? 'Hide evidence' : `Evidence: ${cited.length} fact${cited.length === 1 ? '' : 's'}, ${claim.evidence_ids.length} reference${claim.evidence_ids.length === 1 ? '' : 's'}`}
      </button>
      {open && (
        <div className="st-evidence">
          {cited.map((f) => (
            <section key={f.id} className="st-fact">
              <h4><span className="mono">{f.id}</span> <span className={`st-fact-kind f-${f.kind}`}>{FACT_KIND[f.kind]}{f.basis === 'inferred' ? ' · inferred link' : ''}</span></h4>
              <p>{f.text}</p>
              <ul className="st-refs">{f.references.map((id) => refs[id] && <ReferenceRow key={id} r={refs[id]} repoKey={repoKey} pinned={pinned} />)}</ul>
            </section>
          ))}
          {claim.views.length > 0 && (
            <div className="st-views">
              <span>See it in the architecture:</span>
              {claim.views.map((v, i) => <button key={i} type="button" onClick={() => openView(repoKey, v)}>{VIEW_NAME[v.view]}{v.node || v.entry ? ` · ${v.label}` : ''}</button>)}
            </div>
          )}
          {(claim.limitations.length > 0 || claim.check.notes.length > 0 || claim.check.layer_b_reason) && (
            <ul className="st-limits">
              {claim.check.layer_b_reason && claim.origin === 'model' && <li>Support check: {claim.check.layer_b_reason}</li>}
              {claim.check.notes.map((n, i) => <li key={`n${i}`}>{n}</li>)}
              {claim.limitations.map((l, i) => <li key={`l${i}`}>{l}</li>)}
            </ul>
          )}
        </div>
      )}
    </article>
  );
}
