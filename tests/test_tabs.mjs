// One tab per browser plays the sounds (static/app/js/tabs.js).
//     node --test tests/test_tabs.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { SoundTabs } from "../static/app/js/tabs.js";

function browser() {
  const b = { t: 100000, tabs: new Map(), queue: [] };
  b.open = (id, props = { can: true }) => {
    const tab = new SoundTabs({ id, opened: b.t++, now: () => b.t, post: (m) => b.queue.push(m) });
    b.tabs.set(id, tab);
    tab.say("who");
    tab.update(props);
    b.deliver();
    return tab;
  };
  b.deliver = () => { while (b.queue.length) { const m = b.queue.shift(); for (const x of b.tabs.values()) x.receive(m); } };
  // Every tab gets the sound; messages arrive after all of them, or between them.
  b.sound = ({ between = false, reverse = false } = {}) => {
    b.t += 60000;
    const all = [...b.tabs];
    const out = (reverse ? all.reverse() : all).filter(([, x]) => { const y = x.claim(); if (between) b.deliver(); return y; }).map(([id]) => id);
    b.deliver();
    return out;
  };
  return b;
}

test("a single tab plays, and only when it can", () => {
  const b = browser(), a = b.open("a");
  assert.deepEqual(b.sound(), ["a"]);
  a.update({ can: false });
  assert.deepEqual(b.sound(), []);
});

test("two tabs: the first one opened plays, whatever the order of messages", () => {
  const b = browser();
  b.open("z"); b.open("a");
  for (const between of [false, true]) for (const reverse of [false, true]) {
    for (let i = 0; i < 3; i++) assert.deepEqual(b.sound({ between, reverse }), ["z"]);
  }
});

test("a TV tab comes first; a muted or not yet clicked one doesn't count", () => {
  const b = browser();
  b.open("page");
  const tv = b.open("tv", { tv: true, can: false });
  assert.deepEqual(b.sound(), ["page"]);
  tv.update({ can: true }); b.deliver();
  assert.deepEqual(b.sound(), ["tv"]);
  assert.equal(b.tabs.get("page").leader().id, "tv");
});

test("a closed tab hands over at once, a crashed one after one missed sound", () => {
  const b = browser();
  const first = b.open("first"); b.open("second"); b.open("third");
  first.say("bye"); b.tabs.delete("first"); b.deliver();
  assert.deepEqual(b.sound(), ["second"]);
  b.tabs.delete("second");                          // no goodbye
  assert.deepEqual(b.sound(), []);
  assert.deepEqual(b.sound(), ["third"]);
});

test("two sounds in a row don't make a live tab look crashed", () => {
  const b = browser();
  b.open("first"); const second = b.open("second");
  b.t += 60000;
  assert.equal(second.claim(), false);
  b.t += 50;
  assert.equal(second.claim(), false);
});
