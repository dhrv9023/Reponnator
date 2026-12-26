/**
 * product/AskPage.tsx — Ask your Codebase: questions about one repository, answered from its source, with the lines to check.
 *
 * App mounts this with `key={repoKey}`, and conversation.ts stores one conversation per repository, so neither answers nor the
 * session id ever cross repositories. Answers are untrusted text and are rendered as React text only. A citation says where the
 * answer comes from; it does not prove the answer, and the page says so.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { agreeToCloud, ApiError, apiClient, type Citation, type QAResponse, type RepoDetailResponse } from '../../api/client';
import { navigate } from './nav';
import AnswerText from './AnswerText';
import { askInConversation, forgetConversation, pendingQuestion, readConversation, type Pending, type Turn } from './conversation';
import { openSource, place } from './source';
import { useRepoContext } from '../../app/useRepoContext';

type Problem = { title: string; next: string };

/** What went wrong with a request, in the reader's terms. */
function explain(e: unknown): Problem {
  if (!(e instanceof ApiError)) return { title: 'The backend does not answer.', next: 'Check that CodeAutopsy’s backend is running on this computer, then try again.' };
  if (e.status === 404) return { title: 'This repository is no longer stored.', next: 'Analyse it again from the repositories page.' };
  if (e.status === 400 || e.status === 409) return { title: 'The code index is not ready.', next: 'Finish the analysis first, then ask again.' };
  if (e.status === 422) return { title: 'The question could not be sent.', next: 'Start a new conversation and ask it again.' };
  return { title: 'Something failed while the answer was being written.', next: 'Your question is kept. Try again.' };
}

export default function AskPage({ repoKey }: { repoKey: string }) {
  const [repo, setRepo] = useState<RepoDetailResponse | null>(null);
  const [unavailable, setUnavailable] = useState<Problem | null>(null);
  const [preparing, setPreparing] = useState(false);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [question, setQuestion] = useState(() => new URLSearchParams(window.location.search).get('q') ?? '');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [pending, setPending] = useState<string | null>(null);
  const [error, setError] = useState<Problem | null>(null);
  const [notice, setNotice] = useState('');
  const [cloud, setCloud] = useState<{ model: string; text: string; question: string } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const current = useRef<Pending | null>(null);
  const last = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const live = useRef(true);
  const stamp = repo?.ingested_at ?? '';

  /** Wait for a question that was sent, here or before the page was left. */
  const follow = useCallback((p: Pending, at: string) => {
    current.current = p;
    setPending(p.question);
    p.result.then(() => {
      if (!live.current || current.current !== p) return;
      setTurns(readConversation(repoKey, at).turns);
      setQuestion((q) => (q.trim() === p.question ? '' : q));
      requestAnimationFrame(() => last.current?.scrollIntoView({ block: 'start' }));
    }, (e: unknown) => {
      if (!live.current || current.current !== p) return;
      if (p.stop.signal.aborted) return;
      setQuestion((q) => q || p.question);
      if (e instanceof ApiError && e.cloudModel) setCloud({ model: e.cloudModel, text: e.message, question: p.question });
      else setError(explain(e));
    }).finally(() => { if (live.current && current.current === p) { current.current = null; setPending(null); } });
  }, [repoKey]);

  useEffect(() => {
    live.current = true;
    setUnavailable(null);
    apiClient.getRepoDetail(repoKey).then((r) => {
      if (!live.current) return;
      setRepo(r);
      setTurns(readConversation(repoKey, r.ingested_at).turns);
      const sent = pendingQuestion(repoKey);
      if (sent) follow(sent, r.ingested_at);
      if (!r.phases_complete.includes('chunk')) apiClient.listJobs(repoKey).then((jobs) => live.current && setPreparing(jobs.some((j) => j.status === 'running' || j.status === 'queued')), () => undefined);
    }, (e: unknown) => live.current && setUnavailable(e instanceof ApiError && e.status === 404 ? { title: 'This repository has not been analysed.', next: 'Add it from the repositories page.' } : explain(e)));
    apiClient.getBrief(repoKey).then((b) => live.current && setSuggestions(b.questions), () => undefined);      // without them the field alone is enough
    return () => { live.current = false; };
  }, [repoKey, attempt, follow]);

  const indexed = repo?.phases_complete.includes('chunk') ?? false;
  const ask = (text: string) => {
    const q = text.trim();
    if (!q || pending || !indexed) return;
    setError(null);
    setNotice('');
    setCloud(null);
    follow(askInConversation(repoKey, stamp, q), stamp);
  };
  const stop = () => {
    const p = current.current;
    if (!p) return;
    current.current = null;
    p.stop.abort();
    setPending(null);
    setQuestion((q) => q || p.question);
    setNotice('Stopped. No answer was kept.');
    field.current?.focus();
  };
  const restart = () => {
    current.current = null;
    forgetConversation(repoKey);
    setPending(null); setTurns([]); setError(null); setCloud(null); setNotice(''); setQuestion('');
    field.current?.focus();
  };

  const { commit } = useRepoContext(repoKey);
  const started = turns.length > 0 || pending !== null;
  const name = repo ? `${repo.owner}/${repo.name}` : repoKey.replace('__', '/');
  return (
    <div className="pd-page narrow pd-chat">
      <header className="pd-chat-head">
        <div>
          <h1>Ask your codebase</h1>
          <p className="pd-lead">Answers come only from <b>{name}</b>{commit ? <> at commit <span className="pd-mono">{commit.slice(0, 7)}</span></> : ''}. They can be wrong: open the source to check.</p>
        </div>
        {started && <button type="button" className="pd-button" onClick={restart}>New conversation</button>}
      </header>

      {unavailable && <Trouble problem={unavailable}><button type="button" className="pd-link" onClick={() => setAttempt((n) => n + 1)}>Try again</button><button type="button" className="pd-link" onClick={() => navigate({ view: 'repos' })}>All repositories</button></Trouble>}
      {repo && !indexed && (
        <Trouble problem={preparing ? { title: 'This repository is still being prepared.', next: 'Questions work as soon as its code index is built.' } : { title: 'This repository has no code index yet.', next: 'It has to be built once before you can ask about the code.' }}>
          <button type="button" className="pd-link" onClick={() => navigate({ view: 'ingestion', repo: repoKey, source: `https://github.com/${repo.owner}/${repo.name}` })}>{preparing ? 'Show progress' : 'Build the code index'}</button>
        </Trouble>
      )}

      {!started && indexed && suggestions.length > 0 && (
        <section className="pd-suggest">
          <h2>You could start with</h2>
          <ul className="pd-list">{suggestions.map((s) => <li key={s}><button type="button" className="pd-row" onClick={() => ask(s)}><span>{s}</span></button></li>)}</ul>
        </section>
      )}

      {turns.map((t, i) => <div key={i} ref={i === turns.length - 1 ? last : undefined} className="pd-anchor"><Answer turn={t} onAgain={i === turns.length - 1 && !pending ? () => ask(t.question) : undefined} /></div>)}
      {pending && (
        <article className="pd-turn">
          <h2 className="pd-question">{pending}</h2>
          <p className="pd-status run" role="status">Searching the code and writing an answer</p>
          <Waiting />
        </article>
      )}
      {error && <Trouble problem={error} alert><button type="button" className="pd-link" onClick={() => ask(question)}>Try again</button></Trouble>}
      {cloud && (
        <div className="pd-note" role="alert">
          <b>This question would leave your computer.</b> {cloud.text}
          <div className="pd-note-actions">
            <button type="button" className="pd-link" onClick={() => { agreeToCloud(cloud.model); ask(cloud.question); }}>Send to the cloud model</button>
            <button type="button" className="pd-link" onClick={() => { setCloud(null); setNotice('Nothing was sent.'); field.current?.focus(); }}>Do not send</button>
          </div>
        </div>
      )}
      {notice && <p className="pd-note" role="status">{notice}</p>}

      <form className="pd-ask docked" onSubmit={(e) => { e.preventDefault(); ask(question); }}>
        <textarea ref={field} rows={started ? 1 : 2} maxLength={4000} value={question} aria-label={started ? 'Ask a follow-up' : 'Your question'} placeholder={started ? 'Ask a follow-up' : 'Ask how something works or where it is'} disabled={!indexed}
          onChange={(e) => setQuestion(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); ask(question); } }} />
        {pending ? <button type="button" className="pd-button" onClick={stop}>Stop</button> : <button type="submit" className="pd-button primary" disabled={!indexed || !question.trim()}>Ask</button>}
      </form>
    </div>
  );
}

function Trouble({ problem, alert, children }: { problem: Problem; alert?: boolean; children?: React.ReactNode }) {
  return <div className={`pd-note ${alert ? 'error' : ''}`} role={alert ? 'alert' : 'status'}><b>{problem.title}</b> {problem.next}<div className="pd-note-actions">{children}</div></div>;
}

/** Says after a while that slow is normal. No percentage: how long a model takes is not known. */
function Waiting() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => { const t = window.setInterval(() => setSeconds((s) => s + 1), 1000); return () => window.clearInterval(t); }, []);
  return seconds < 8 ? null : <p className="pd-muted">{seconds < 45 ? 'A model on this computer can take up to a minute, longer for the first question.' : 'Still working. You can leave this page and come back, or stop and ask something narrower.'}</p>;
}

const REASONS: Record<string, Problem> = {
  timeout: { title: 'The language model took too long, so there is no answer.', next: 'Try again, or ask about one file or function.' },
  model_missing: { title: 'The selected model is not installed or not known, so there is no answer.', next: 'Install a local model with “ollama pull” and its name, or correct the name in codeautopsy/.env, then try again.' },
  model_unavailable: { title: 'No language model answered.', next: 'Check that Ollama is running, or that the chosen provider is set up. A question for a local model is never sent to a cloud service.' },
  key_missing: { title: 'The chosen cloud model has no key, so nothing was sent.', next: 'Add its key to codeautopsy/.env, or set LLM_PROVIDER=ollama, and restart the backend.' },
  key_refused: { title: 'The cloud service refused the key.', next: 'Check the key in codeautopsy/.env, or set LLM_PROVIDER=ollama, and restart the backend. No other model was asked.' },
  quota: { title: 'The limit of the cloud model is used up.', next: 'Wait and try again, or set LLM_PROVIDER=ollama and restart the backend. No other model was asked.' },
  busy: { title: 'The cloud service is overloaded and did not answer after several tries.', next: 'Try again in a few minutes. No other model was asked.' },
  bad_answer: { title: 'The cloud model sent no usable answer.', next: 'Try again, or ask it in other words.' },
};

function Answer({ turn: { question, response }, onAgain }: { turn: Turn; onAgain?: () => void }) {
  const { mode, citations } = response;
  const { text, notes, declined } = readable(response);
  const named = citations.filter((c) => c.named), related = citations.filter((c) => !c.named);
  const again = onAgain && <button type="button" className="pd-link" onClick={onAgain}>Ask again</button>;
  if (mode === 'evidence_only') {
    return (
      <article className="pd-turn">
        <h2 className="pd-question">{question}</h2>
        <Trouble problem={REASONS[response.reason ?? ''] ?? REASONS.model_unavailable}>{again}</Trouble>
        <Sources title="Code that search found" note="Not an answer: these are the closest matches." items={citations} />
      </article>
    );
  }
  if (mode === 'clarify') return <article className="pd-turn"><h2 className="pd-question">{question}</h2><AnswerText text={text} sources={[]} /></article>;
  return (
    <article className="pd-turn">
      <h2 className="pd-question">{question}</h2>
      {mode === 'insufficient' && <p className="pd-note"><b>Not enough evidence.</b> The code that was found does not {declined ? 'answer this' : 'answer this fully'}. It may still be in the repository: name a file, class or function to narrow the search.</p>}
      {!declined && <AnswerText text={text} sources={named} />}
      {notes.map((n) => <p key={n} className="pd-note">{n}</p>)}
      {named.length > 0 && <Sources title="Sources" items={named} numbered />}
      {related.length > 0 && mode !== 'insufficient' && (named.length > 0
        ? <details className="pd-detail"><summary>{related.length} other {related.length === 1 ? 'place' : 'places'} that search found</summary><Sources items={related} /></details>
        : <Sources title="Related code" note="The answer names none of these places, so check it with care." items={related} />)}
      {citations.length === 0 && mode !== 'insufficient' && <p className="pd-note">No source was found for this answer, so do not rely on it.</p>}
    </article>
  );
}

function Sources({ title, note, items, numbered }: { title?: string; note?: string; items: Citation[]; numbered?: boolean }) {
  if (!items.length) return null;
  return (
    <>
      {title && <h3 className="pd-sources">{title}{note && <span> {note}</span>}</h3>}
      <ul className={`pd-cites ${numbered ? 'numbered' : ''}`}>
        {items.map((c, i) => {
          const ref = { path: c.filename, start: c.line_start, end: c.line_end, label: c.symbol };
          return <li key={c.chunk_id ?? i}>{numbered && <span className="pd-n" aria-hidden="true">{i + 1}</span>}<button type="button" className="pd-link pd-mono" title="View source" onClick={() => openSource(ref)}>{place(ref)}</button>{c.symbol && <span className="pd-muted">{c.symbol}</span>}</li>;
        })}
      </ul>
    </>
  );
}

/** The model's text without what the backend adds for other clients (its source list and its warnings, shown apart from the answer). */
function readable({ answer }: QAResponse): { text: string; notes: string[]; declined: boolean } {
  const notes: string[] = [];
  const text = answer.split('\n---\n')[0].split('\n').filter((line) => {
    const l = line.trim();
    if (l.startsWith('⚠️')) { notes.push(l.replace(/^⚠️\s*/, '').replace(/`/g, '')); return false; }
    if (l.startsWith('[The answer was cut off')) { notes.push('The answer reached the length limit and stops early. Ask about one part of it.'); return false; }
    return true;
  }).join('\n').trim();
  return { text, notes, declined: /^(insufficient context|i (don't|do not) have enough verified context|i couldn't find|i could not find)/i.test(text) };
}
