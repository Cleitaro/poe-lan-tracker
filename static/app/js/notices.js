// The world map's banners, one at a time: 6 s each, 3 s while others wait. The hub decides
// which events get one (event.notice, see moments.py). No DOM here, so it can be tested with
// node (tests/test_notices.mjs). Times are in ms, from any clock.

export const SHOW_MS = 6000, BUSY_MS = 3000, MAX_WAIT_MS = 30000;

export class Notices {
  constructor() { this.clear(); }

  clear() { this.current = null; this.since = 0; this.waiting = []; }

  /** Something to show, now or soon? */
  get busy() { return !!this.current || this.waiting.length > 0; }

  add(ev, t) { this.waiting.push({ ev, at: t }); this.tick(t); }

  /** An event changed (a partner finished the act too): same banner, new text. */
  update(ev) {
    if (this.current?.id === ev.id) this.current = ev;
    for (const w of this.waiting) if (w.ev.id === ev.id) w.ev = ev;
  }

  /** The event to show at time t, or null. */
  tick(t) {
    this.waiting = this.waiting.filter((w) => t - w.at <= MAX_WAIT_MS);
    if (this.current && t - this.since < (this.waiting.length ? BUSY_MS : SHOW_MS)) return this.current;
    this.current = this.waiting.shift()?.ev || null;
    this.since = t;
    return this.current;
  }
}
