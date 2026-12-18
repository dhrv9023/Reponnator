/**
 * architecture/layout.ts — positions for the nodes of a view. Pure and deterministic: same view, same picture.
 *
 * Nested layered layout, written here because the project has no graph library and needs only this much:
 *  1. Every group is laid out on its own, innermost first; its parent then treats it as one box.
 *  2. Inside a group, arrows between its members (or between things inside them) decide the layers: what points
 *     comes before what is pointed at. Cycles are broken by ignoring one arrow for layering only; it is still drawn.
 *  3. Arrows that skip layers get invisible stops, so that they run between boxes instead of through them.
 *  4. A few barycentre sweeps order each layer to reduce crossings.
 * Members without any arrow are placed in a grid after the layers.
 *  5. An arrow that would still run behind a box it does not belong to is led around it: otherwise it would look as if it
 *     started or ended there. Labels are placed where they cover neither a box nor another label, or left out until hover.
 *
 * Both reading directions are tried; the one that can be shown larger wins.
 */
import type { ArchitectureView, ViewEdge, ViewNode } from './types';

export interface Rect { x: number; y: number; w: number; h: number }
export interface Point { x: number; y: number }
/** `label` is null if no free place was found; `behind` counts foreign boxes the arrow still passes. */
export interface Path { d: string; mid: Point; label: Point | null; behind: number }
export interface Layout { rects: Map<string, Rect>; paths: Map<string, Path>; width: number; height: number }

export const NODE_W = 208;
export const NODE_H = 54;
const GAP = 26;            // between boxes of one layer
const LAYER_GAP = 76;      // between layers
const LABEL_GAP = 164;     // between columns when arrow labels have to fit in between
const LABELS = 14;         // up to this many arrows are labelled permanently
const PAD = 18;            // inside a group frame
const HEADER = 40;         // title of a group frame
const STOP = 10;           // width of an invisible stop

type Dir = 'down' | 'right';
interface Item { id: string; w: number; h: number; stop?: boolean }
interface Link { key: string; from: string; to: string }
interface Placed { pos: Map<string, Point>; stops: Map<string, Point[]>; w: number; h: number }

export function layoutView(view: ArchitectureView): Layout {
  const size = (l: Layout) => Math.min(1, 860 / l.width, 700 / l.height);
  const right = layoutIn(view, 'right'), down = layoutIn(view, 'down');
  return size(down) > size(right) * 1.05 ? down : right;
}

/** Text on an arrow. */
export const edgeText = (e: ViewEdge) => shorten(e.line ? `${e.label} · line ${e.line}` : e.label, 34);
export const shorten = (s: string, max: number) => (s.length <= max ? s : `${s.slice(0, max - 1)}…`);
export const LABEL_H = 18;
export const labelWidth = (s: string) => s.length * 5.7 + 10;

function layoutIn(view: ArchitectureView, dir: Dir): Layout {
  const labelled = view.edges.length <= LABELS;
  const layerGap = dir === 'right' && labelled ? LABEL_GAP : LAYER_GAP;
  const byId = new Map(view.nodes.map((n) => [n.id, n]));
  const children = new Map<string | null, ViewNode[]>();
  for (const n of view.nodes) {
    const list = children.get(n.parent) ?? [];
    list.push(n);
    children.set(n.parent, list);
  }
  const ancestors = (id: string): string[] => {
    const out = [id];
    for (let p = byId.get(id)?.parent; p; p = byId.get(p)?.parent) out.push(p);
    return out;
  };

  const placedGroups = new Map<string | null, Placed>();
  const sizes = new Map<string, { w: number; h: number }>();
  const place = (group: string | null): Placed => {
    const members = children.get(group) ?? [];
    const items: Item[] = members.map((n) => {
      if (!n.is_group) return { id: n.id, w: NODE_W, h: NODE_H };
      const inner = place(n.id);
      const size = { w: Math.max(NODE_W, inner.w) + 2 * PAD, h: inner.h + HEADER + PAD };
      sizes.set(n.id, size);
      return { id: n.id, ...size };
    });
    const inside = new Set(items.map((i) => i.id));
    const links = new Map<string, Link>();
    for (const e of view.edges) {
      const from = ancestors(e.source).find((a) => inside.has(a));
      const to = ancestors(e.target).find((a) => inside.has(a));
      if (from && to && from !== to) links.set(`${from}\n${to}`, { key: `${from}\n${to}`, from, to });
    }
    const result = layered(items, [...links.values()], dir, layerGap);
    placedGroups.set(group, result);
    return result;
  };
  const root = place(null);

  const rects = new Map<string, Rect>();
  const origins = new Map<string | null, Point>([[null, { x: 0, y: 0 }]]);
  const assign = (group: string | null) => {
    const at = origins.get(group)!;
    const placed = placedGroups.get(group)!;
    for (const n of children.get(group) ?? []) {
      const p = placed.pos.get(n.id)!;
      const size = sizes.get(n.id) ?? { w: NODE_W, h: NODE_H };
      rects.set(n.id, { x: at.x + p.x, y: at.y + p.y, ...size });
      if (n.is_group) {
        const innerW = placedGroups.get(n.id)!.w;
        origins.set(n.id, { x: at.x + p.x + (size.w - innerW) / 2, y: at.y + p.y + HEADER });
        assign(n.id);
      }
    }
  };
  assign(null);

  const boxes = view.nodes.filter((n) => !n.is_group).map((n) => ({ id: n.id, ...rects.get(n.id)! }));
  const paths = new Map<string, Path>();
  const curves = new Map<string, Curve[]>();
  for (const e of view.edges) {
    const a = rects.get(e.source), b = rects.get(e.target);
    if (!a || !b) continue;
    const parent = byId.get(e.source)?.parent ?? null;
    let stops: Point[] = [];
    if (parent === (byId.get(e.target)?.parent ?? null)) {
      const at = origins.get(parent)!;
      stops = (placedGroups.get(parent)?.stops.get(`${e.source}\n${e.target}`) ?? []).map((p) => ({ x: p.x + at.x, y: p.y + at.y }));
    }
    const own = new Set([...ancestors(e.source), ...ancestors(e.target)]);
    const others = boxes.filter((x) => !own.has(x.id) && !ancestors(x.id).some((p) => p === e.source || p === e.target));
    const best = around(a, b, stops, dir, others);
    curves.set(e.id, best.curves);
    paths.set(e.id, { d: draw(best.curves), mid: sample(best.curves, 0.5), label: null, behind: best.behind });
  }
  if (labelled) placeLabels(view.edges, paths, curves, boxes);
  // detours may leave the frame of the nodes
  let x0 = 0, y0 = 0, x1 = root.w, y1 = root.h;
  for (const c of [...curves.values()].flat()) for (const p of [c.a, c.b]) { x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x); y1 = Math.max(y1, p.y); }
  if (x0 < 0 || y0 < 0) return shift({ rects, paths, width: x1 - x0, height: y1 - y0 }, curves, -x0, -y0);
  return { rects, paths, width: x1, height: y1 };
}

function shift(l: Layout, curves: Map<string, Curve[]>, dx: number, dy: number): Layout {
  const m = (p: Point) => ({ x: p.x + dx, y: p.y + dy });
  return {
    ...l, rects: new Map([...l.rects].map(([k, v]) => [k, { ...v, ...m(v) }])),
    paths: new Map([...l.paths].map(([k, v]) => [k, { ...v, d: draw(curves.get(k)!.map((c) => ({ a: m(c.a), c1: m(c.c1), c2: m(c.c2), b: m(c.b) }))), mid: m(v.mid), label: v.label && m(v.label) }])),
  };
}

// ---------------------------------------------------------------------------
// Layers
// ---------------------------------------------------------------------------

function layered(items: Item[], links: Link[], dir: Dir, layerGap: number): Placed {
  const byId = new Map(items.map((i) => [i.id, i]));
  const linked = new Set(links.flatMap((l) => [l.from, l.to]));
  const main = items.filter((i) => linked.has(i.id)).map((i) => i.id).sort();
  const alone = items.filter((i) => !linked.has(i.id));
  const along = (i: Item) => (dir === 'down' ? i.h : i.w);      // size in the direction of the layers
  const across = (i: Item) => (dir === 'down' ? i.w : i.h);

  const forward = acyclic(main, links);
  const layerOf = longestPath(main, forward);

  // split layers that would become too long to read
  const limit = dir === 'down' ? 1500 : 900;
  const rows: string[][] = [];
  const rowOf = new Map<string, number>();
  for (let l = 0; l <= Math.max(-1, ...layerOf.values()); l++) {
    const ids = main.filter((id) => layerOf.get(id) === l);
    const total = ids.reduce((s, id) => s + across(byId.get(id)!) + GAP, 0);
    const parts = Math.max(1, Math.ceil(total / limit));
    const per = Math.ceil(ids.length / parts);
    for (let k = 0; k < ids.length; k += per) {
      const row = ids.slice(k, k + per);
      row.forEach((id) => rowOf.set(id, rows.length));
      rows.push(row);
    }
  }

  // invisible stops where an arrow passes a layer
  const all = new Map<string, Item>(byId);
  const next = new Map<string, string[]>(), prev = new Map<string, string[]>();
  const chains = new Map<string, string[]>();
  const connect = (a: string, b: string) => {
    next.set(a, [...(next.get(a) ?? []), b]);
    prev.set(b, [...(prev.get(b) ?? []), a]);
  };
  for (const l of links) {
    const [a, b] = rowOf.get(l.from)! <= rowOf.get(l.to)! ? [l.from, l.to] : [l.to, l.from];
    let last = a;
    const chain: string[] = [];
    for (let r = rowOf.get(a)! + 1; r < rowOf.get(b)!; r++) {
      const id = `stop:${l.key}:${r}`;
      all.set(id, { id, w: STOP, h: STOP, stop: true });
      rows[r].push(id);
      rowOf.set(id, r);
      chain.push(id);
      connect(last, id);
      last = id;
    }
    if (rowOf.get(a) !== rowOf.get(b)) connect(last, b);
    chains.set(l.key, a === l.from ? chain : chain.reverse());
  }

  // order
  const index = new Map<string, number>();
  const reindex = (row: string[]) => row.forEach((id, i) => index.set(id, i));
  rows.forEach(reindex);
  const sweep = (row: string[], near: Map<string, string[]>) => {
    const key = new Map(row.map((id) => {
      const ns = near.get(id) ?? [];
      return [id, ns.length ? ns.reduce((s, n) => s + index.get(n)!, 0) / ns.length : index.get(id)!];
    }));
    row.sort((a, b) => key.get(a)! - key.get(b)! || (a < b ? -1 : 1));
    reindex(row);
  };
  for (let i = 0; i < 6; i++) {
    for (let r = 1; r < rows.length; r++) sweep(rows[r], prev);
    for (let r = rows.length - 2; r >= 0; r--) sweep(rows[r], next);
  }

  // coordinates across the layers: start packed, then pull every box towards its neighbours
  const centre = new Map<string, number>();
  for (const row of rows) {
    let c = 0;
    for (const id of row) { const s = across(all.get(id)!); centre.set(id, c + s / 2); c += s + GAP; }
    const shift = (c - GAP) / 2;
    row.forEach((id) => centre.set(id, centre.get(id)! - shift));
  }
  const gap = (a: string, b: string) => (across(all.get(a)!) + across(all.get(b)!)) / 2 + GAP;
  const pull = (row: string[], near: Map<string, string[]>) => {
    const want = row.map((id) => {
      const ns = near.get(id) ?? [];
      return ns.length ? ns.reduce((s, n) => s + centre.get(n)!, 0) / ns.length : centre.get(id)!;
    });
    const low = [...want], high = [...want];
    for (let i = 1; i < row.length; i++) low[i] = Math.max(low[i], low[i - 1] + gap(row[i - 1], row[i]));
    for (let i = row.length - 2; i >= 0; i--) high[i] = Math.min(high[i], high[i + 1] - gap(row[i], row[i + 1]));
    const at = row.map((_, i) => (low[i] + high[i]) / 2);       // the mean of two valid placements is valid
    row.forEach((id, i) => centre.set(id, at[i]));
  };
  for (let i = 0; i < 8; i++) {
    for (let r = 1; r < rows.length; r++) pull(rows[r], prev);
    for (let r = rows.length - 2; r >= 0; r--) pull(rows[r], next);
  }

  // to points
  const pos = new Map<string, Point>();
  const stopAt = new Map<string, Point>();
  let start = Infinity, end = 0, depth = 0;
  for (const row of rows) for (const id of row) {
    start = Math.min(start, centre.get(id)! - across(all.get(id)!) / 2);
    end = Math.max(end, centre.get(id)! + across(all.get(id)!) / 2);
  }
  if (!rows.length) start = 0;
  for (const row of rows) {
    const size = Math.max(...row.map((id) => along(all.get(id)!)));
    for (const id of row) {
      const item = all.get(id)!;
      const c = centre.get(id)! - start, d = depth + (size - along(item)) / 2;
      const p = dir === 'down' ? { x: c - item.w / 2, y: d } : { x: d, y: c - item.h / 2 };
      if (item.stop) stopAt.set(id, { x: p.x + STOP / 2, y: p.y + STOP / 2 }); else pos.set(id, p);
    }
    depth += size + layerGap;
  }
  let w = dir === 'down' ? end - start : depth - layerGap;
  let h = dir === 'down' ? depth - layerGap : end - start;
  if (!rows.length) { w = 0; h = 0; }

  // members without arrows: a grid below; a column when reading to the right, so that none hides another's arrows
  if (alone.length) {
    const top = rows.length ? h + LAYER_GAP * 0.7 : 0;
    const columns = dir === 'down' ? 4 : Math.ceil(alone.length / 8);
    const target = Math.max(w, Math.min(alone.length, columns) * (NODE_W + GAP) - GAP);
    let x = 0, y = top, rowH = 0;
    for (const i of [...alone].sort((a, b) => b.h - a.h || (a.id < b.id ? -1 : 1))) {
      if (x > 0 && x + i.w > target) { x = 0; y += rowH + GAP; rowH = 0; }
      pos.set(i.id, { x, y });
      x += i.w + GAP; rowH = Math.max(rowH, i.h); w = Math.max(w, x - GAP);
    }
    h = y + rowH;
  }
  return { pos, stops: new Map([...chains].map(([k, ids]) => [k, ids.map((id) => stopAt.get(id)!)])), w, h };
}

/** Links without the ones that close a cycle (depth-first, in id order). */
function acyclic(ids: string[], links: Link[]): Link[] {
  const out = new Map<string, Link[]>();
  const incoming = new Map<string, number>();
  for (const l of [...links].sort((a, b) => (a.key < b.key ? -1 : 1))) {
    out.set(l.from, [...(out.get(l.from) ?? []), l]);
    incoming.set(l.to, (incoming.get(l.to) ?? 0) + 1);
  }
  const state = new Map<string, 1 | 2>();
  const keep: Link[] = [];
  const visit = (root: string) => {
    const stack: { id: string; i: number }[] = [{ id: root, i: 0 }];
    state.set(root, 1);
    while (stack.length) {
      const top = stack[stack.length - 1];
      const l = (out.get(top.id) ?? [])[top.i++];
      if (!l) { state.set(top.id, 2); stack.pop(); continue; }
      if (state.get(l.to) === 1) continue;
      keep.push(l);
      if (!state.has(l.to)) { state.set(l.to, 1); stack.push({ id: l.to, i: 0 }); }
    }
  };
  // begin where nothing points, then where the surplus of outgoing arrows is largest
  const surplus = (id: string) => (out.get(id)?.length ?? 0) - (incoming.get(id) ?? 0);
  for (const id of [...ids].sort((a, b) => Number((incoming.get(a) ?? 0) > 0) - Number((incoming.get(b) ?? 0) > 0) || surplus(b) - surplus(a) || (a < b ? -1 : 1))) if (!state.has(id)) visit(id);
  return keep;
}

function longestPath(ids: string[], links: Link[]): Map<string, number> {
  const layer = new Map(ids.map((id) => [id, 0]));
  const left = new Map(ids.map((id) => [id, 0]));
  const out = new Map<string, string[]>();
  for (const l of links) { left.set(l.to, left.get(l.to)! + 1); out.set(l.from, [...(out.get(l.from) ?? []), l.to]); }
  const queue = ids.filter((id) => !left.get(id));
  for (let i = 0; i < queue.length; i++) {
    for (const t of out.get(queue[i]) ?? []) {
      layer.set(t, Math.max(layer.get(t)!, layer.get(queue[i])! + 1));
      left.set(t, left.get(t)! - 1);
      if (!left.get(t)) queue.push(t);
    }
  }
  return layer;
}

// ---------------------------------------------------------------------------
// Arrows
// ---------------------------------------------------------------------------

interface Curve { a: Point; c1: Point; c2: Point; b: Point }

/** Smooth curve from the border of `a` to the border of `b` through `stops`. */
function route(a: Rect, b: Rect, stops: Point[], dir: Dir): Curve[] {
  const ca = { x: a.x + a.w / 2, y: a.y + a.h / 2 }, cb = { x: b.x + b.w / 2, y: b.y + b.h / 2 };
  const vertical = (q: Rect, p: Point) => (dir === 'down' ? p.y < q.y || p.y > q.y + q.h : !(p.x < q.x || p.x > q.x + q.w));
  const border = (q: Rect, c: Point, p: Point) => {
    const v = vertical(q, p);
    return v ? { x: c.x, y: p.y >= c.y ? q.y + q.h : q.y, v } : { x: p.x >= c.x ? q.x + q.w : q.x, y: c.y, v };
  };
  const points = [border(a, ca, stops[0] ?? cb), ...stops.map((p) => ({ ...p, v: dir === 'down' })), border(b, cb, stops[stops.length - 1] ?? ca)];
  return points.slice(1).map((q, i) => {
    const p = points[i], mx = (p.x + q.x) / 2, my = (p.y + q.y) / 2;
    return { a: p, c1: p.v ? { x: p.x, y: my } : { x: mx, y: p.y }, c2: q.v ? { x: q.x, y: my } : { x: mx, y: q.y }, b: q };
  });
}

function at(c: Curve, t: number): Point {
  const u = 1 - t, w = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
  return { x: w[0] * c.a.x + w[1] * c.c1.x + w[2] * c.c2.x + w[3] * c.b.x, y: w[0] * c.a.y + w[1] * c.c1.y + w[2] * c.c2.y + w[3] * c.b.y };
}
function sample(cs: Curve[], t: number): Point {
  const x = Math.min(cs.length - 1e-9, t * cs.length);
  return at(cs[Math.floor(x)], x - Math.floor(x));
}
const r = (n: number) => Math.round(n * 10) / 10;
const draw = (cs: Curve[]) => `M${r(cs[0].a.x)} ${r(cs[0].a.y)}${cs.map((c) => ` C${r(c.c1.x)} ${r(c.c1.y)} ${r(c.c2.x)} ${r(c.c2.y)} ${r(c.b.x)} ${r(c.b.y)}`).join('')}`;

function hits(cs: Curve[], others: Rect[]): Rect[] {
  const found = new Set<Rect>();
  for (const c of cs) for (let i = 0; i <= 24; i++) {
    const p = at(c, i / 24);
    for (const o of others) if (p.x > o.x - 3 && p.x < o.x + o.w + 3 && p.y > o.y - 3 && p.y < o.y + o.h + 3) found.add(o);
  }
  return [...found];
}

/** The route that passes behind the fewest foreign boxes: the direct one, or a lane beside the boxes in its way. */
function around(a: Rect, b: Rect, stops: Point[], dir: Dir, others: Rect[]): { curves: Curve[]; behind: number } {
  const direct = route(a, b, stops, dir);
  let best = { curves: direct, behind: hits(direct, others).length, cost: 0 };
  if (!best.behind) return best;
  const from = { x: a.x + a.w / 2, y: a.y + a.h / 2 }, to = { x: b.x + b.w / 2, y: b.y + b.h / 2 };
  for (const side of [-1, 1]) {
    let blocked = hits(direct, others);
    for (let round = 0; round < 6; round++) {
      const lane = (o: Rect) => (dir === 'down' ? (side < 0 ? o.x : o.x + o.w) : side < 0 ? o.y : o.y + o.h) + side * 13;
      const edge = side < 0 ? Math.min(...blocked.map(lane)) : Math.max(...blocked.map(lane));
      const lo = (o: Rect) => (dir === 'down' ? o.y : o.x) - 8, hi = (o: Rect) => (dir === 'down' ? o.y + o.h : o.x + o.w) + 8;
      const start = Math.min(...blocked.map(lo)), end = Math.max(...blocked.map(hi));
      const ahead = dir === 'down' ? to.y >= from.y : to.x >= from.x;
      const pass = (ahead ? [start, end] : [end, start]).map((m) => (dir === 'down' ? { x: edge, y: m } : { x: m, y: edge }));
      const curves = route(a, b, pass, dir);
      const left = hits(curves, others);
      const cost = Math.abs(edge - (dir === 'down' ? (from.x + to.x) / 2 : (from.y + to.y) / 2));
      if (left.length < best.behind || (left.length === best.behind && best.cost > 0 && cost < best.cost)) best = { curves, behind: left.length, cost };
      const more = left.filter((o) => !blocked.includes(o));
      if (!more.length) break;
      blocked = [...blocked, ...more];
    }
  }
  return best;
}

/** Put each label on its arrow where it covers nothing. */
function placeLabels(edges: ViewEdge[], paths: Map<string, Path>, curves: Map<string, Curve[]>, boxes: Rect[]) {
  const taken: Rect[] = [...boxes];
  for (const e of edges) {
    const cs = curves.get(e.id), path = paths.get(e.id);
    if (!cs || !path) continue;
    const w = labelWidth(edgeText(e));
    for (const t of [0.5, 0.58, 0.42, 0.66, 0.34, 0.74, 0.26, 0.82, 0.18]) {
      const p = sample(cs, t), box = { x: p.x - w / 2 - 2, y: p.y - LABEL_H / 2 - 1, w: w + 4, h: LABEL_H + 2 };
      if (taken.some((o) => box.x < o.x + o.w && o.x < box.x + box.w && box.y < o.y + o.h && o.y < box.y + box.h)) continue;
      taken.push(box);
      path.label = p;
      break;
    }
  }
}

/** Arrow state after the reader has hidden some relationship types or states. Null: nothing of it is left. */
export function filterEdge(e: ViewEdge, hiddenTypes: ReadonlySet<string>, established: boolean, inferred: boolean): ViewEdge | null {
  const parts = e.parts.filter((p) => !hiddenTypes.has(p.type) && (p.resolution === 'established' ? established : inferred));
  if (!parts.length) return null;
  if (parts.length === e.parts.length) return e;
  const states = new Set(parts.map((p) => p.resolution));
  return { ...e, parts, types: [...new Set(parts.map((p) => p.type))], resolution: states.size === 2 ? 'mixed' : parts[0].resolution };
}
