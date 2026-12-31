// The world map's banners, one at a time (static/app/js/notices.js), and one pass of the TV
// scene through the acts (static/app/js/map-layout.js).
//     node --test tests/test_notices.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { Notices } from "../static/app/js/notices.js";
import { passStep } from "../static/app/js/map-layout.js";

const ev = (id, text = "") => ({ id, text });

test("a single banner stays 6 s", () => {
  const n = new Notices();
  n.add(ev(1), 0);
  assert.equal(n.tick(5900)?.id, 1);
  assert.equal(n.tick(6000), null);
  assert.equal(n.busy, false);
});

test("banners arriving together take turns, 3 s each while others wait", () => {
  const n = new Notices();
  n.add(ev(1), 0); n.add(ev(2), 100); n.add(ev(3), 200);
  assert.equal(n.tick(2900).id, 1);
  assert.equal(n.tick(3000).id, 2);
  assert.equal(n.tick(6000).id, 3);
  assert.equal(n.tick(11900).id, 3);          // the last one gets its 6 s
  assert.equal(n.tick(12000), null);
});

test("a late arrival shortens the banner on screen, never below 3 s", () => {
  const n = new Notices();
  n.add(ev(1), 0); n.add(ev(2), 4000);
  assert.equal(n.current.id, 2);
  n.add(ev(3), 5000);
  assert.equal(n.current.id, 2);
});

test("what waited over 30 s is dropped", () => {
  const n = new Notices();
  for (let i = 1; i <= 15; i++) n.add(ev(i), 0);
  const seen = new Set();
  for (let t = 0; t < 60000; t += 250) { const e = n.tick(t); if (e) seen.add(e.id); }
  assert.deepEqual([...seen], [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]);
});

test("a partner joins the banner, on screen or waiting", () => {
  const n = new Notices();
  n.add(ev(1), 0); n.add(ev(2), 0);
  n.update(ev(1, "together")); n.update(ev(2, "too")); n.update(ev(9));
  assert.equal(n.current.text, "together");
  assert.equal(n.tick(3000).text, "too");
});

test("the TV scene shows each act once, then ends", () => {
  assert.deepEqual(passStep([1, 3], null, 0, 20), { act: 1, next: true });
  assert.deepEqual(passStep([1, 3], 1, 19, 20), { act: 1 });
  assert.deepEqual(passStep([1, 3], 1, 20, 20), { act: 3, next: true });
  assert.deepEqual(passStep([1, 3], 3, 20, 20), { act: 3, done: true });
  assert.deepEqual(passStep([1, 5], 3, 4, 20), { act: 5, next: true });       // act 3 emptied
  assert.deepEqual(passStep([1, 2], 3, 4, 20), { act: 3, done: true });
});
