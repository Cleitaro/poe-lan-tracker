// Which tab of this browser plays the sounds. Every tab gets every sound from the hub, so
// without this a dashboard and a guide side by side would play everything twice.
//
// Tabs tell each other what they are over a BroadcastChannel; each one works out the same
// answer: a TV tab first, then the tab opened first, among those able to play. No timers:
// browsers slow them down in hidden tabs, and the game usually hides this one.
// No DOM here, so it can be tested with node (tests/test_tabs.mjs).

const GRACE_MS = 2000;    // time a tab has to show it got the same sound as us

export class SoundTabs {
  /** post(msg): send to the other tabs. now(): milliseconds. */
  constructor({ id, opened, post, now = () => Date.now() }) {
    this.me = { id, opened, tv: false, can: false };
    this.post = post;
    this.now = now;
    this.peers = new Map();   // id -> {id, opened, tv, can, heard, waiting}
  }

  say(type = "here") { this.post({ type, ...this.me }); }

  /** Something changed here: {tv, can}. Tells the others only when it did. */
  update(next) {
    if (Object.keys(next).every((k) => this.me[k] === next[k])) return false;
    Object.assign(this.me, next);
    this.say();
    return true;
  }

  /** A message from another tab. */
  receive(msg) {
    if (!msg?.id || msg.id === this.me.id) return;
    if (msg.type === "bye") { this.peers.delete(msg.id); return; }
    this.peers.set(msg.id, { id: msg.id, opened: msg.opened, tv: !!msg.tv, can: !!msg.can, heard: this.now(), waiting: null });
    if (msg.type === "who") this.say();
  }

  /** The other tab that plays instead of this one, or null. */
  leader() {
    const before = (a, b) => (a.tv !== b.tv ? a.tv : a.opened !== b.opened ? a.opened < b.opened : a.id < b.id);
    let best = null;
    for (const p of this.peers.values()) if (p.can && before(p, best || this.me)) best = p;
    return best;
  }

  /** A sound just arrived: is it for this tab? Call it for every sound, in every tab. */
  claim() {
    this.say();                                   // "I got it too": shows this tab is alive
    if (!this.me.can) return false;
    for (let p = this.leader(); p; p = this.leader()) {
      const t = this.now();
      if (p.waiting == null || t - p.waiting <= GRACE_MS) {
        // Not heard from about this sound yet: if that is still so at the next one, it crashed.
        if (p.waiting == null && t - p.heard > GRACE_MS) p.waiting = t;
        return false;
      }
      this.peers.delete(p.id);
    }
    return true;
  }
}
