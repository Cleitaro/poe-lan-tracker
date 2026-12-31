// World map: which acts to show, and where things go on the map. No DOM here, so it can be
// tested with node (tests/test_map_layout.mjs). Sizes are in pixels of the map on screen.

/** A pin (fraction of the picture) → fraction of the framed part the screens show. */
export function toFrame([x, y], [cx, cy, cw], size, ratio) {
  const ch = (cw * size[0]) / ratio / size[1];
  return [(x - cx) / cw, (y - cy) / ch];
}

/**
 * The acts to rotate through, and why:
 *   live     acts with an online player, in act order
 *   endgame  everyone online is beyond the campaign: the last act
 *   offline  nobody online: the act last played
 *   empty    nobody known: Act 1
 * players: [{online, seen_at, map: {act, end} | null}]
 */
export function actsToShow(players, lastAct) {
  const known = players.filter((p) => p.map?.act);
  const online = known.filter((p) => p.online);
  const live = [...new Set(online.filter((p) => !p.map.end).map((p) => p.map.act))].sort((a, b) => a - b);
  if (live.length) return { acts: live, why: "live" };
  if (online.length) return { acts: [lastAct], why: "endgame" };
  if (known.length) {
    const last = known.reduce((a, b) => ((b.seen_at || 0) > (a.seen_at || 0) ? b : a));
    return { acts: [last.map.end ? lastAct : last.map.act], why: "offline" };
  }
  return { acts: [1], why: "empty" };
}

/** The act after `act` in the rotation (which `act` may have left meanwhile). */
export const nextAct = (acts, act) => acts.find((a) => a > act) ?? acts[0];

/** Players standing (almost) on the same spot share one waypoint: [{x, y, items}]. By
 *  distance, not by zone: some zones are pinned on top of each other. */
export function groupNear(items, dist) {
  const groups = [];
  for (const it of items) {
    const g = groups.find((o) => Math.hypot(o.x - it.x, o.y - it.y) <= dist);
    if (g) g.items.push(it); else groups.push({ x: it.x, y: it.y, items: [it] });
  }
  return groups;
}

const overlap = (a, b) =>
  Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) *
  Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));

/**
 * Where each label goes: below its waypoint if there is room, else above, right or left,
 * wherever it hides the least of the other labels, players and waypoints.
 * labels: [{x, y, w, h}] (x, y = the waypoint), r: radius to stay clear of,
 * icons: [[x, y]] other waypoints, icon: their radius. Returns [{x, y}] top left corners.
 */
export function placeLabels(labels, r, { w, h }, icons = [], icon = 0) {
  const square = (x, y, s) => ({ x: x - s, y: y - s, w: 2 * s, h: 2 * s });
  const rings = labels.map((l) => square(l.x, l.y, r));
  const spots = icons.map(([x, y]) => square(x, y, icon));
  const inside = (v, size, max) => Math.max(0, Math.min(max - size, v));
  const placed = [];
  return labels.map((l, i) => {
    const cx = inside(l.x - l.w / 2, l.w, w), cy = inside(l.y - l.h / 2, l.h, h);
    const options = [
      { x: cx, y: l.y + r }, { x: cx, y: l.y - r - l.h },
      { x: l.x + r, y: cy }, { x: l.x - r - l.w, y: cy },
      ...[r, -r].flatMap((d) => [l.x, l.x - l.w].map((x) => ({ x: inside(x, l.w, w), y: d > 0 ? l.y + d : l.y + d - l.h }))),
    ].map((o) => ({ ...o, w: l.w, h: l.h }));
    let best = null, least = Infinity;
    options.forEach((o, order) => {
      const out = o.w * o.h - overlap(o, { x: 0, y: 0, w, h });
      const cost = 10 * out + order * 0.02 * o.w * o.h
        + 4 * placed.reduce((s, p) => s + overlap(o, p), 0)
        + 3 * rings.reduce((s, p, j) => s + (j === i ? 0 : overlap(o, p)), 0)
        + 0.5 * spots.reduce((s, p) => s + overlap(o, p), 0);
      if (cost < least) { least = cost; best = o; }
    });
    placed.push(best);
    return { x: best.x, y: best.y };
  });
}

/**
 * The TV's Map scene goes through the acts once. The act to show after `elapsed` seconds on
 * `act` (null: the scene starts): {act, next: it changed, done: every act was shown}.
 */
export function passStep(acts, act, elapsed, sec) {
  if (act == null) return { act: acts[0], next: true };
  if (acts.includes(act) && elapsed < sec) return { act };
  const next = acts.find((a) => a > act);
  return next ? { act: next, next: true } : { act, done: true };
}
