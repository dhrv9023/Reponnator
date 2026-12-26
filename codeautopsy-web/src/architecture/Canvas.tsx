/**
 * architecture/Canvas.tsx — draws one view as SVG: pan, zoom, selection.
 *
 * Labels are React text nodes inside <text>, so markup in a repository name is shown, never interpreted. Nothing here builds
 * HTML strings, and no diagram language (Mermaid) is involved.
 */
import { forwardRef, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { HEADER_H, type Transform } from './constants';
import { edgeText, LABEL_H, labelWidth, NODE_H, NODE_W, type Layout } from './layout';
import type { Selection, ViewEdge, ViewNode } from './types';

export interface CanvasHandle { fit: () => void; zoom: (factor: number) => void; centre: (id: string) => void }

interface Props {
  nodes: ViewNode[];
  edges: ViewEdge[];
  layout: Layout;
  selection: Selection;
  /** Changes when a different picture is shown: the canvas then fits it to the screen. */
  fitKey: string;
  /** Node that was just opened or closed: it keeps its place on the screen. */
  anchor: string | null;
  onSelect: (s: Selection) => void;
  onToggle: (node: ViewNode) => void;
}

const MIN = 0.12, MAX = 2.5;
const BAR = 60;             // kept free at the bottom for the zoom buttons
/** Left edge for the first picture on a phone: the topmost box in the middle, never leaving a gap at the left. */
const startX = (layout: Layout, width: number) => {
  const top = [...layout.rects.values()].sort((a, b) => a.y - b.y || a.x - b.x)[0];
  return top ? Math.min(12, width / 2 - (top.x + top.w / 2) * SMALL_SCREEN) : 12;
};
const SMALL_SCREEN = 0.72;  // smallest first zoom on a phone
const clamp = (k: number) => Math.min(MAX, Math.max(MIN, k));

const Canvas = forwardRef<CanvasHandle, Props>(function Canvas({ nodes, edges, layout, selection, fitKey, anchor, onSelect, onToggle }, ref) {
  const box = useRef<HTMLDivElement>(null);
  const [t, setT] = useState<Transform>({ x: 0, y: 0, k: 1 });
  const [hover, setHover] = useState<string | null>(null);
  const pointers = useRef(new Map<number, { x: number; y: number }>());
  const moved = useRef(false);
  const previous = useRef<{ key: string; layout: Layout } | null>(null);

  /** Shows the whole picture. `readable`: on a small screen start at a size that can be read, from the top left, and let the user pan. */
  const fit = useCallback((readable = false) => {
    const r = box.current?.getBoundingClientRect();
    if (!r || !r.width || !layout.width) return;
    const k = Math.min(1.15, clamp(Math.min((r.width - 64) / layout.width, (r.height - 32 - BAR) / layout.height)));
    if (readable && r.width < 700 && k < SMALL_SCREEN) { setT({ k: SMALL_SCREEN, x: startX(layout, r.width), y: 20 }); return; }
    setT({ k, x: (r.width - layout.width * k) / 2, y: Math.max(32, (r.height - BAR - layout.height * k) / 2) });
  }, [layout]);

  const zoomAt = useCallback((factor: number, cx?: number, cy?: number) => {
    const r = box.current?.getBoundingClientRect();
    if (!r) return;
    const px = cx ?? r.width / 2, py = cy ?? r.height / 2;
    setT((o) => { const k = clamp(o.k * factor); return { k, x: px - ((px - o.x) * k) / o.k, y: py - ((py - o.y) * k) / o.k }; });
  }, []);

  const centre = useCallback((id: string) => {
    const r = box.current?.getBoundingClientRect(), n = layout.rects.get(id);
    if (r && n) setT((o) => { const k = Math.max(o.k, 0.75); return { k, x: r.width / 2 - (n.x + n.w / 2) * k, y: r.height / 2 - (n.y + Math.min(n.h, 200) / 2) * k }; });
  }, [layout]);
  useImperativeHandle(ref, () => ({ fit: () => fit(), zoom: (f) => zoomAt(f), centre }), [fit, zoomAt, centre]);

  useLayoutEffect(() => {
    const before = previous.current;
    previous.current = { key: fitKey, layout };
    const a = anchor && before?.layout.rects.get(anchor), b = anchor && layout.rects.get(anchor);
    if (before && before.key === fitKey && a && b) setT((o) => ({ ...o, x: o.x + (a.x - b.x) * o.k, y: o.y + (a.y - b.y) * o.k }));
    else if (!before || before.key !== fitKey || before.layout !== layout) fit(true);
  }, [layout, fitKey, anchor, fit]);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015)), e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener('wheel', wheel, { passive: false });
    return () => el.removeEventListener('wheel', wheel);
  }, [zoomAt]);

  const down = (e: React.PointerEvent) => {
    pointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    moved.current = false;
  };
  const move = (e: React.PointerEvent) => {
    const old = pointers.current.get(e.pointerId);
    if (!old) return;
    const dx = e.clientX - old.x, dy = e.clientY - old.y;
    if (!moved.current && Math.hypot(dx, dy) < 4) return;
    if (!moved.current) { moved.current = true; box.current?.setPointerCapture(e.pointerId); }
    const now = { x: e.clientX, y: e.clientY };
    const other = [...pointers.current].find(([id]) => id !== e.pointerId)?.[1];
    if (other) {
      const r = box.current!.getBoundingClientRect();
      const ratio = Math.hypot(now.x - other.x, now.y - other.y) / Math.max(1, Math.hypot(old.x - other.x, old.y - other.y));
      zoomAt(ratio, (now.x + other.x) / 2 - r.left, (now.y + other.y) / 2 - r.top);
    } else setT((o) => ({ ...o, x: o.x + dx, y: o.y + dy }));
    pointers.current.set(e.pointerId, now);
  };
  const up = (e: React.PointerEvent) => { pointers.current.delete(e.pointerId); };
  const click = (s: Selection) => (e: React.MouseEvent) => { e.stopPropagation(); if (!moved.current) onSelect(s); };

  // What belongs to the selection or to the box under the pointer stays bright
  const lit = useMemo(() => {
    const id = selection?.id ?? hover;
    if (!id) return null;
    const n = new Set<string>(), es = new Set<string>();
    const parents = new Map(nodes.map((x) => [x.id, x.parent]));
    const inside = (x: string, frame: string) => { for (let p: string | null | undefined = x; p; p = parents.get(p)) if (p === frame) return true; return false; };
    for (const e of edges) if (e.id === id || inside(e.source, id) || inside(e.target, id)) { es.add(e.id); n.add(e.source); n.add(e.target); }
    for (const x of nodes) if (inside(x.id, id)) n.add(x.id);
    for (const x of [...n]) for (let p = parents.get(x); p; p = parents.get(p)) n.add(p);
    return es.size || selection ? { n, es } : null;
  }, [selection, hover, nodes, edges]);

  const depth = useMemo(() => {
    const parents = new Map(nodes.map((x) => [x.id, x.parent]));
    return (id: string) => { let d = 0; for (let p = parents.get(id); p; p = parents.get(p)) d++; return d; };
  }, [nodes]);
  const groups = nodes.filter((n) => n.is_group).sort((a, b) => depth(a.id) - depth(b.id));
  const boxes = nodes.filter((n) => !n.is_group);

  const key = (act: () => void) => (e: React.KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); e.stopPropagation(); act(); } };
  const toggle = (n: ViewNode, x: number, y: number) => n.expandable && (
    <g className="ar-toggle" role="button" tabIndex={0} aria-label={`${n.is_group ? 'Collapse' : 'Expand'} ${n.label}`} transform={`translate(${x} ${y})`}
      onClick={(e) => { e.stopPropagation(); if (!moved.current) onToggle(n); }} onKeyDown={key(() => onToggle(n))}>
      <rect width={22} height={22} rx={5} /><path d={n.is_group ? 'M6 11h10' : 'M6 11h10M11 6v10'} />
    </g>
  );

  return (
    <div className="ar-canvas" ref={box} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onClick={() => { if (!moved.current) onSelect(null); }}>
      <svg width="100%" height="100%" role="group" aria-label="Architecture diagram">
        <defs>
          {['line', 'lit'].map((m) => (
            <marker key={m} id={`ar-arrow-${m}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path className={`ar-head-${m}`} d="M0 0.8 7 4 0 7.2z" /></marker>
          ))}
        </defs>
        <g transform={`translate(${t.x} ${t.y}) scale(${t.k})`}>
          {groups.map((n) => {
            const r = layout.rects.get(n.id);
            return r && (
              <g key={n.id} className={cls('ar-group', `c-${n.category}`, selection?.id === n.id && 'selected', lit && !lit.n.has(n.id) && 'dim')} transform={`translate(${r.x} ${r.y})`} role="button" tabIndex={0} aria-label={`${n.label}, ${n.kind}, group`}
                data-node={n.id} onClick={click({ kind: 'node', id: n.id })} onKeyDown={key(() => onSelect({ kind: 'node', id: n.id }))}>
                <rect width={r.w} height={r.h} rx={10} />
                <text className="ar-group-label" x={14} y={25}>{fitText(n.label, Math.max(12, (r.w - 70) / 12))}<tspan className="ar-group-sub" dx={8}>{fitText(n.sub, Math.max(6, (r.w - 62 - Math.min(n.label.length, (r.w - 70) / 12) * 7.8) / 6))}</tspan></text>
                {toggle(n, r.w - 30, (HEADER_H - 22) / 2)}
              </g>
            );
          })}
          {edges.map((e) => {
            const p = layout.paths.get(e.id);
            if (!p) return null;
            const on = lit?.es.has(e.id);
            return (
              <g key={e.id} className={cls('ar-edge', e.resolution, on && 'lit', lit && !on && 'dim', selection?.id === e.id && 'selected')} data-edge={e.id} data-behind={p.behind} role="button" tabIndex={0}
                aria-label={`${nodes.find((n) => n.id === e.source)?.label} ${e.label} ${nodes.find((n) => n.id === e.target)?.label}, ${e.resolution}`} onClick={click({ kind: 'edge', id: e.id })} onKeyDown={key(() => onSelect({ kind: 'edge', id: e.id }))}>
                <path className="ar-hit" d={p.d} /><path className="ar-line" d={p.d} markerEnd={`url(#ar-arrow-${on ? 'lit' : 'line'})`} />
                {p.label && <EdgeLabel text={edgeText(e)} {...p.label} />}
              </g>
            );
          })}
          {boxes.map((n) => {
            const r = layout.rects.get(n.id);
            if (!r) return null;
            const hidden = n.attributes.hidden ?? 0, open = n.attributes.unresolved ?? 0;
            const room = n.expandable ? 22 : 26;
            return (
              <g key={n.id} className={cls('ar-node', `c-${n.category}`, selection?.id === n.id && 'selected', lit && !lit.n.has(n.id) && 'dim')} style={{ transform: `translate(${r.x}px, ${r.y}px)` }} role="button" tabIndex={0} aria-label={`${n.label}, ${n.kind}`}
                data-node={n.id} onClick={click({ kind: 'node', id: n.id })} onDoubleClick={() => n.expandable && onToggle(n)} onKeyDown={key(() => onSelect({ kind: 'node', id: n.id }))} onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
                <title>{n.label}</title>
                <rect className="ar-box" width={NODE_W} height={NODE_H} rx={7} /><rect className="ar-bar" x={0} y={9} width={3} height={NODE_H - 18} rx={1.5} />
                <text className="ar-label" x={14} y={23}>{fitText(n.label, room, n.category === 'module' || n.category === 'symbol')}</text>
                <text className="ar-sub" x={14} y={40}>{fitText(hidden || open ? [n.sub, hidden && `${hidden} more`, open && `${open} open`].filter(Boolean).join(' · ') : n.sub, 32)}</text>
                {toggle(n, NODE_W - 28, 8)}
              </g>
            );
          })}
          {/* labels without a permanent place appear above everything while their arrow is lit */}
          {lit && edges.map((e) => { const p = layout.paths.get(e.id); return p && !p.label && lit.es.has(e.id) && <g key={e.id} className="ar-edge lit"><EdgeLabel text={edgeText(e)} {...p.mid} /></g>; })}
        </g>
      </svg>
    </div>
  );
});
export default Canvas;

function EdgeLabel({ text, x, y }: { text: string; x: number; y: number }) {
  const w = labelWidth(text);
  return <g className="ar-edge-label" transform={`translate(${x - w / 2} ${y - LABEL_H / 2})`}><rect width={w} height={LABEL_H} rx={4} /><text x={w / 2} y={12.5} textAnchor="middle">{text}</text></g>;
}

const cls = (...names: (string | false | null | undefined)[]) => names.filter(Boolean).join(' ');

/** Shorten to what fits. Paths and symbols keep their end, which is the part that tells them apart. */
function fitText(s: string, max: number, keepEnd = false): string {
  const n = Math.floor(max);
  return s.length <= n ? s : keepEnd ? `…${s.slice(-(n - 1))}` : `${s.slice(0, n - 1)}…`;
}
