/**
 * product/SourcePanel.tsx — the lines behind a citation or a file reference, read-only.
 *
 * Beside the page on wide screens, so an answer and its source can be read together; a full-screen dialog on small ones.
 * The page keeps its state underneath: Escape or Close returns to the control that was used. App mounts it with a key made of the
 * repository and the screen, so a file never stays open over another repository. Source is untrusted and only ever React text.
 */
import { useEffect, useRef, useState } from 'react';
import { ApiError, apiClient, type SourceWindow } from '../../api/client';
import { isGitHub } from './nav';
import { OPEN_SOURCE, place, type SourceRef } from './source';

const WIDE = '(min-width: 1100px)';

export default function SourcePanel({ repoKey }: { repoKey: string }) {
  const [ref, setRef] = useState<SourceRef | null>(null);
  const [file, setFile] = useState<SourceWindow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches);
  const panel = useRef<HTMLElement>(null);
  const opener = useRef<HTMLElement | null>(null);
  const isOpen = ref !== null;

  useEffect(() => {
    const open = (e: Event) => {
      const from = document.activeElement as HTMLElement | null;
      if (from && !panel.current?.contains(from)) opener.current = from;
      setRef((e as CustomEvent<SourceRef>).detail);
    };
    const media = window.matchMedia(WIDE);
    const resized = () => setWide(media.matches);
    window.addEventListener(OPEN_SOURCE, open);
    media.addEventListener('change', resized);
    return () => { window.removeEventListener(OPEN_SOURCE, open); media.removeEventListener('change', resized); };
  }, []);

  useEffect(() => {
    if (!ref) return;
    let live = true;
    setFile(null);
    setError(null);
    panel.current?.focus({ preventScroll: true });
    apiClient.getSource(repoKey, ref.path, ref.start, ref.end).then(
      (w) => live && setFile(w),
      (e: unknown) => live && setError(e instanceof ApiError ? (e.status === 404 ? 'This file is not stored with the analysis, so it cannot be shown here.' : 'The file could not be read.') : 'The backend does not answer.'),
    );
    return () => { live = false; };
  }, [ref, repoKey, attempt]);

  // the lines of interest, a little below the top
  useEffect(() => {
    if (file) panel.current?.querySelector('.hit')?.scrollIntoView({ block: ref?.start ? 'center' : 'start' });
  }, [file, ref]);

  const close = () => { setRef(null); if (opener.current?.isConnected) opener.current.focus(); };

  // a full-screen panel covers the page, so the page must not take focus behind it
  useEffect(() => {
    if (!isOpen || wide) return;
    const behind = [...document.querySelectorAll<HTMLElement>('.app-header, .app-main')];
    behind.forEach((el) => { el.inert = true; });
    return () => behind.forEach((el) => { el.inert = false; });
  }, [isOpen, wide]);
  useEffect(() => {
    if (!isOpen) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape' && !document.querySelector('.app-palette')) close(); };
    window.addEventListener('keydown', key);
    return () => window.removeEventListener('keydown', key);
  }, [isOpen]);

  if (!ref) return null;
  const start = ref.start ?? 0, end = Math.max(start, ref.end ?? start);
  const last = file ? file.first_line + file.lines.length - 1 : 0;
  const fragment = start ? `#L${start}${end > start ? `-L${end}` : ''}` : '';
  return (
    <aside className="sp" ref={panel} tabIndex={-1} aria-label={`Source of ${ref.path}`} {...(wide ? {} : { role: 'dialog', 'aria-modal': true })}>
      <header className="sp-head">
        <div>
          <h2 className="pd-mono">{place(ref)}</h2>
          <p className="pd-muted">
            {ref.label && <>{ref.label} · </>}
            {file && (file.commit_sha ? <>commit <span className="pd-mono">{file.commit_sha.slice(0, 7)}</span></> : 'commit not recorded')}
            {isGitHub(file?.source_url) && <> · <a href={`${file.source_url}${fragment}`} target="_blank" rel="noopener noreferrer">Open on GitHub</a></>}
          </p>
        </div>
        <button type="button" className="pd-button" onClick={close}>Close</button>
      </header>
      {error && <p className="pd-note error" role="alert">{error} <button type="button" className="pd-link" onClick={() => setAttempt((n) => n + 1)}>Try again</button></p>}
      {!file && !error && <p className="pd-muted sp-wait" role="status">Loading the source…</p>}
      {file?.lines.some((l) => l.includes('***')) && <p className="pd-muted sp-masked">*** replaces text that could be a secret. The original is in the repository.</p>}
      {file && (
        <div className="sp-code" tabIndex={0} role="region" aria-label={start ? `Code, lines ${start} to ${end} are highlighted` : 'Code'}>
          {file.first_line > 1 && <p className="pd-muted">Lines 1 to {file.first_line - 1} are not shown.</p>}
          <pre>{file.lines.map((line, i) => {
            const n = file.first_line + i;
            return <div key={n} className={start && n >= start && n <= end ? 'hit' : undefined}><span aria-hidden="true">{n}</span>{line || ' '}</div>;
          })}</pre>
          {last < file.total_lines && <p className="pd-muted">Lines {last + 1} to {file.total_lines} are not shown.</p>}
        </div>
      )}
    </aside>
  );
}
