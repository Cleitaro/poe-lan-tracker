// Sound playback. The hub decides which sound an event plays; this only plays it.
//
// Only the TV plays race sounds (the desktop uses this for previews in the settings).
// Rules on screen: one sound at a time; a more important sound cuts a less important one,
// and a less (or equally) important one arriving within 2 s of the current one is dropped.
// The same event can't sound again within its cooldown. Sounds are cut at max_sec.
//
// Browsers block audio until the page has been clicked once, so the TV shows a chip until
// then. Mute and volume are per screen (saved in this browser), not on the hub.

const LS_KEY = "poe-tv-audio";
const DROP_WINDOW_MS = 2000;

let prefs = { muted: false, volume: 0.8 };
try { prefs = { ...prefs, ...JSON.parse(localStorage.getItem(LS_KEY) || "{}") }; } catch { /* private mode */ }

let clicked = false;
const markActive = () => { clicked = true; for (const fn of listeners) fn(); };
addEventListener("pointerdown", markActive, { capture: true });
addEventListener("keydown", markActive, { capture: true });

const listeners = new Set();
/** Called when mute / volume / unlock change (to redraw the TV controls). */
export const onAudioChange = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
const notify = () => { for (const fn of listeners) fn(); };

export const unlocked = () => clicked || !!navigator.userActivation?.hasBeenActive;
export const audioPrefs = () => ({ ...prefs });

export function setPrefs(p) {
  prefs = { ...prefs, ...p };
  prefs.volume = Math.max(0, Math.min(1, Number(prefs.volume) || 0));
  try { localStorage.setItem(LS_KEY, JSON.stringify(prefs)); } catch { /* ignore */ }
  if (current?.el) current.el.volume = clampVol(current.vol);
  if (prefs.muted) stop();
  notify();
}

const clampVol = (v) => Math.max(0, Math.min(1, v * prefs.volume));

let current = null;            // {key, prio, el, startedAt, timer}
const lastByKey = new Map();   // key -> ms

export function stop() {
  if (!current) return;
  clearTimeout(current.timer);
  try { current.el?.pause(); } catch { /* ignore */ }
  try { speechSynthesis.cancel(); } catch { /* no TTS */ }
  current = null;
}

function speak(text, vol) {
  if (!text || !("speechSynthesis" in window)) return;
  const u = new SpeechSynthesisUtterance(text);
  u.volume = vol;
  u.rate = 1.05;
  speechSynthesis.cancel();
  speechSynthesis.speak(u);
}

/**
 * Play a sound from the hub: {key, prio, src, vol, say?, cooldown, max_sec}.
 * opts.force: a preview (ignores mute, cooldown and priority). Returns true if it played.
 */
export function play(snd, opts = {}) {
  if (!snd || (!snd.src && !snd.say)) return false;
  const t = performance.now();
  if (!opts.force) {
    if (prefs.muted || !unlocked()) return false;
    const last = lastByKey.get(snd.key);
    if (last != null && t - last < (snd.cooldown ?? 3) * 1000) return false;
    const busy = current && (current.el ? !current.el.paused && !current.el.ended : t - current.startedAt < 3000);
    if (busy && (snd.prio ?? 0) <= current.prio && t - current.startedAt < DROP_WINDOW_MS) return false;
  }
  stop();
  lastByKey.set(snd.key, t);
  const vol = opts.force ? (snd.vol ?? 0.8) : clampVol(snd.vol ?? 0.8);
  const entry = { key: snd.key, prio: snd.prio ?? 0, el: null, startedAt: t, timer: null, vol: snd.vol ?? 0.8 };
  current = entry;
  if (!snd.src) {
    speak(snd.say, vol);
    return true;
  }
  const el = new Audio(snd.src);
  el.volume = vol;
  entry.el = el;
  el.addEventListener("ended", () => { if (current === entry) { speak(snd.say, vol); } });
  entry.timer = setTimeout(() => { if (current === entry) { el.pause(); speak(snd.say, vol); } },
    (snd.max_sec || 10) * 1000);
  el.play().catch(() => { if (current === entry) current = null; });
  return true;
}

/** Length of a sound in seconds (null if the browser can't read it). */
export function measure(src) {
  return new Promise((resolve) => {
    const el = new Audio();
    const done = (v) => { el.src = ""; resolve(v); };
    el.preload = "metadata";
    el.addEventListener("loadedmetadata", () => done(Number.isFinite(el.duration) ? el.duration : null));
    el.addEventListener("error", () => done(null));
    setTimeout(() => done(null), 5000);
    el.src = src;
  });
}
