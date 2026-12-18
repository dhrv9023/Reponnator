/**
 * academy/blocks.tsx — renders `Block`s (see types.ts) to React.
 *
 * Stateless except for three small interactions: copying code, expanding
 * collapsibles / interview answers, and revealing quiz answers (the
 * "show answer only when requested" requirement).
 */
import { useState, type ReactNode } from 'react';
import type { Block, Diagram, DiagramNode, GraphNode } from './types';
import { tokenize } from './highlight';

/** Inline markup: `code` and **bold** (bold may contain code). Anything else is plain text (React escapes it). */
export function Inline({ text }: { text: string }): ReactNode {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((part, i) => {
        if (part.startsWith('`') && part.endsWith('`') && part.length > 2) return <code key={i} className="ac-inline-code">{part.slice(1, -1)}</code>;
        if (part.startsWith('**') && part.endsWith('**') && part.length > 4) return <strong key={i}><Inline text={part.slice(2, -2)} /></strong>;
        return <span key={i}>{part}</span>;
      })}
    </>
  );
}

function CodeBlock({ lang, title, code }: { lang: string; title?: string; code: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code);
    } catch {
      // Clipboard API needs a secure context; fall back for plain-http dev servers.
      const ta = document.createElement('textarea');
      ta.value = code;
      document.body.appendChild(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };
  return (
    <figure className="ac-code">
      <figcaption className="ac-code-bar">
        <span>{title ?? lang}</span>
        <button type="button" onClick={copy} aria-label="Copy code">{copied ? 'Copied ✓' : 'Copy'}</button>
      </figcaption>
      <pre><code>{tokenize(code, lang).map((t, i) => <span key={i} className={`tk-${t.kind}`}>{t.text}</span>)}</code></pre>
    </figure>
  );
}

function Node({ n }: { n: DiagramNode }) {
  return (
    <div className={`ac-node tone-${n.tone ?? 'default'}`}>
      <div className="ac-node-title">{n.title}</div>
      {n.sub && <div className="ac-node-sub">{n.sub}</div>}
    </div>
  );
}

function NodeChain({ nodes, vertical }: { nodes: DiagramNode[]; vertical?: boolean }) {
  return (
    <div className={`ac-chain ${vertical ? 'vertical' : ''}`}>
      {nodes.map((n, i) => (
        <div className="ac-chain-item" key={i}>
          <Node n={n} />
          {i < nodes.length - 1 && <span className="ac-arrow" aria-hidden="true">{vertical ? '↓' : '→'}</span>}
        </div>
      ))}
    </div>
  );
}

function GraphSvg({ d }: { d: Extract<Diagram, { kind: 'graph' }> }) {
  const byId = new Map<string, GraphNode>(d.nodes.map((n) => [n.id, n]));
  const R = 24;
  return (
    <svg className="ac-graph" viewBox={`0 0 ${d.width} ${d.height}`} role="img" aria-label={d.caption ?? 'graph diagram'}>
      <defs>
        <marker id="ac-arrowhead" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M0,0 L10,5 L0,10 z" fill="currentColor" />
        </marker>
      </defs>
      {d.edges.map((e, i) => {
        const a = byId.get(e.from);
        const b = byId.get(e.to);
        if (!a || !b) return null;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const len = Math.hypot(dx, dy) || 1;
        const x1 = a.x + (dx / len) * R, y1 = a.y + (dy / len) * R;
        const x2 = b.x - (dx / len) * (R + 4), y2 = b.y - (dy / len) * (R + 4);
        return (
          <g key={i} className={e.dashed ? 'edge dashed' : 'edge'}>
            <line x1={x1} y1={y1} x2={x2} y2={y2} markerEnd="url(#ac-arrowhead)" />
            {e.label && <text x={(x1 + x2) / 2} y={(y1 + y2) / 2 - 6} textAnchor="middle">{e.label}</text>}
          </g>
        );
      })}
      {d.nodes.map((n) => (
        <g key={n.id} className={`gnode tone-${n.tone ?? 'default'}`}>
          <circle cx={n.x} cy={n.y} r={R} />
          <text x={n.x} y={n.y + 4} textAnchor="middle">{n.label}</text>
        </g>
      ))}
    </svg>
  );
}

function DiagramView({ d }: { d: Diagram }) {
  return (
    <figure className="ac-diagram">
      {d.kind === 'flow' && <NodeChain nodes={d.nodes} />}
      {d.kind === 'layers' && <NodeChain nodes={d.layers} vertical />}
      {d.kind === 'graph' && <GraphSvg d={d} />}
      {d.kind === 'compare' && (
        <div className="ac-compare">
          <div><div className="ac-compare-title bad">{d.before.title}</div><NodeChain nodes={d.before.nodes} vertical /></div>
          <div><div className="ac-compare-title good">{d.after.title}</div><NodeChain nodes={d.after.nodes} vertical /></div>
        </div>
      )}
      {d.caption && <figcaption><Inline text={d.caption} /></figcaption>}
    </figure>
  );
}

function Reveal({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className={`ac-reveal ${open ? 'open' : ''}`}>
      <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)}>{open ? 'Hide answer' : label}</button>
      {open && <div className="ac-reveal-body">{children}</div>}
    </div>
  );
}

export function BlockView({ b, roadmap }: { b: Block; roadmap?: ReactNode }): ReactNode {
  switch (b.t) {
    case 'h2': return <h2 id={b.id} className="ac-h2"><a href={`#${b.id}`} onClick={(e) => { e.preventDefault(); document.getElementById(b.id)?.scrollIntoView({ behavior: 'smooth' }); }}>{b.text}</a></h2>;
    case 'h3': return <h3 className="ac-h3">{b.text}</h3>;
    case 'p': return <p className="ac-p"><Inline text={b.text} /></p>;
    case 'ul': return <ul className="ac-list">{b.items.map((it, i) => <li key={i}><Inline text={it} /></li>)}</ul>;
    case 'ol': return <ol className="ac-list">{b.items.map((it, i) => <li key={i}><Inline text={it} /></li>)}</ol>;
    case 'code': return <CodeBlock lang={b.lang} title={b.title} code={b.code} />;
    case 'callout': return (
      <aside className={`ac-callout ${b.tone}`}>
        <div className="ac-callout-title">{b.title}</div>
        <div><Inline text={b.text} /></div>
      </aside>
    );
    case 'diagram': return <DiagramView d={b.diagram} />;
    case 'table': return (
      <div className="ac-table-wrap">
        <table className="ac-table">
          <thead><tr>{b.head.map((h, i) => <th key={i}>{h}</th>)}</tr></thead>
          <tbody>{b.rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}><Inline text={c} /></td>)}</tr>)}</tbody>
        </table>
      </div>
    );
    case 'details': return (
      <details className="ac-details">
        <summary>{b.summary}</summary>
        <div>{b.blocks.map((x, i) => <BlockView key={i} b={x} roadmap={roadmap} />)}</div>
      </details>
    );
    case 'qa': return (
      <div className="ac-qa">
        {b.items.map((it, i) => (
          <details key={i} className="ac-qa-item">
            <summary><span className={`lvl ${it.level ?? 'basic'}`}>{it.level ?? 'basic'}</span> <Inline text={it.q} /></summary>
            <div className="ac-qa-a"><Inline text={it.a} /></div>
          </details>
        ))}
      </div>
    );
    case 'quiz': return (
      <ol className="ac-quiz">
        {b.items.map((it, i) => (
          <li key={i}>
            <div><Inline text={it.q} /></div>
            <Reveal label="Show answer"><Inline text={it.a} /></Reveal>
          </li>
        ))}
      </ol>
    );
    case 'roadmap': return <>{roadmap}</>;
  }
}
