// The world map's rotation and layout (static/app/js/map-layout.js).
//     node --test tests/test_map_layout.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { actsToShow, nextAct, groupNear, placeLabels, toFrame } from "../static/app/js/map-layout.js";

const p = (act, { online = true, end = false, seen_at = 0 } = {}) => ({ online, seen_at, map: act ? { act, end } : null });

test("only acts with an online campaign player rotate, in act order", () => {
  assert.deepEqual(actsToShow([p(3), p(1), p(3), p(2, { online: false }), p(6, { end: true }), p(0)], 6), { acts: [1, 3], why: "live" });
});

test("nobody left in the campaign, nobody online, nobody at all", () => {
  assert.deepEqual(actsToShow([p(6, { end: true }), p(2, { online: false })], 6), { acts: [6], why: "endgame" });
  assert.deepEqual(actsToShow([p(4, { online: false, seen_at: 5 }), p(2, { online: false, seen_at: 9 })], 6), { acts: [2], why: "offline" });
  assert.deepEqual(actsToShow([p(3, { online: false, end: true })], 6), { acts: [6], why: "offline" });
  assert.deepEqual(actsToShow([p(0)], 6), { acts: [1], why: "empty" });
});

test("the rotation goes on when the shown act empties", () => {
  assert.equal(nextAct([1, 3, 5], 3), 5);
  assert.equal(nextAct([1, 3, 5], 5), 1);
  assert.equal(nextAct([1, 5], 3), 5);
  assert.equal(nextAct([2], 2), 2);
});

test("players on the same spot share a waypoint, neighbours don't", () => {
  const g = groupNear([{ x: 100, y: 100, n: "a" }, { x: 106, y: 98, n: "b" }, { x: 180, y: 100, n: "c" }], 40);
  assert.deepEqual(g.map((o) => o.items.map((i) => i.n)), [["a", "b"], ["c"]]);
});

test("a pin follows the framing", () => {
  assert.deepEqual(toFrame([0.5, 0.5], [0, 0, 1], [2000, 1000], 2), [0.5, 0.5]);
  assert.deepEqual(toFrame([0.5, 0.5], [0.25, 0.25, 0.5], [2000, 1000], 2), [0.5, 0.5]);
  assert.deepEqual(toFrame([0.25, 0.25], [0.25, 0.25, 0.5], [2000, 1000], 2), [0, 0]);
});

const box = { w: 1920, h: 890 }, R = 45;
const rect = (l, at) => ({ ...at, w: l.w, h: l.h });
const hit = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

test("a label goes below its waypoint, or above at the bottom edge", () => {
  const l = { x: 900, y: 400, w: 200, h: 60 };
  assert.deepEqual(placeLabels([l], R, box), [{ x: 800, y: 445 }]);
  assert.deepEqual(placeLabels([{ ...l, y: 860 }], R, box), [{ x: 800, y: 755 }]);
});

test("labels stay on the map and off each other", () => {
  const spots = [[1814, 608], [1798, 520], [1771, 407], [1650, 610], [1401, 862], [1166, 639], [30, 20], [60, 100]];
  const labels = spots.map(([x, y]) => ({ x, y, w: 260, h: 64 }));
  const at = placeLabels(labels, R, box, spots, 28).map((o, i) => rect(labels[i], o));
  at.forEach((a, i) => {
    assert.ok(a.x >= 0 && a.y >= 0 && a.x + a.w <= box.w && a.y + a.h <= box.h, `label ${i} is off the map`);
    at.slice(i + 1).forEach((b, j) => assert.ok(!hit(a, b), `labels ${i} and ${i + 1 + j} overlap`));
  });
});
