// Sound playback. The hub decides which sound an event plays; this only plays it.
//
// The TV plays race sounds, and so do the other screens once switched on (screen-sound.js).
// The settings use this for previews.
// Rules on screen: one sound at a time; a more important sound cuts a less important one,
// and a less (or equally) important one arriving within 2 s of the current one is dropped.
// The same event can't sound again within its cooldown. Sounds are cut at max_sec.
//
// Browsers block audio until the page has been clicked once, so the screen says so until
// then. Mute and volume are saved in this browser, not on the hub: one set for the TV view
// (sound on by default), one for all the other pages (off by default).

const PROFILES = {
  tv: { key: "poe-tv-audio", defaults: { muted: false, volume: 0.8 } },
  screen: { key: "poe-screen-audio", defaults: { muted: true, volume: 0.8 } },
};
const DROP_WINDOW_MS = 2000;

let profile = PROFILES.screen;
let prefs = load();
function load() {
  try { return { ...profile.defaults, ...JSON.parse(localStorage.getItem(profile.key) || "{}") }; }
  catch { return { ...profile.defaults }; }   // private mode
}

/** Use the TV's mute and volume ("tv") or the other pages' ("screen"). */
export function useAudio(name) {
  if (profile === PROFILES[name]) return;
  stop();
  profile = PROFILES[name];
  prefs = load();
}
// Changed in another tab of this browser.
addEventListener("storage", (e) => {
  if (e.key !== profile.key) return;
  prefs = load();
  apply();
});

let clicked = false;
const markActive = () => { if (clicked) return; clicked = true; for (const fn of listeners) fn(); };
addEventListener("pointerdown", markActive, { capture: true });
addEventListener("keydown", markActive, { capture: true });

const listeners = new Set();
/** Called when mute / volume / unlock change (to redraw the TV controls). */
export const onAudioChange = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };
const notify = () => { for (const fn of listeners) fn(); };

// One audio element for every sound: an iPhone only lets a page play an element that was
// started by a tap, so the first click starts this one with silence.
const player = new Audio();
const SILENCE = "data:audio/wav;base64,UklGRiYAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQIAAACAgA==";
addEventListener("click", function prime() {
  removeEventListener("click", prime, true);
  if (current) return;                             // already playing: nothing to unlock
  player.src = SILENCE;
  player.play().catch(() => {});
  try { speechSynthesis.speak(new SpeechSynthesisUtterance("")); } catch { /* no TTS */ }
}, true);

export const unlocked = () => clicked || !!navigator.userActivation?.hasBeenActive;
export const audioPrefs = () => ({ ...prefs });

export function setPrefs(p) {
  prefs = { ...prefs, ...p };
  prefs.volume = Math.max(0, Math.min(1, Number(prefs.volume) || 0));
  try { localStorage.setItem(profile.key, JSON.stringify(prefs)); } catch { /* ignore */ }
  apply();
}

function apply() {
  if (current?.el) current.el.volume = clampVol(current.vol);
  if (prefs.muted) stop();
  notify();
}

const clampVol = (v) => Math.max(0, Math.min(1, v * prefs.volume));

let current = null;            // {key, prio, el, startedAt, timer}
const lastByKey = new Map();   // cooldown key -> ms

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
 * Play a sound from the hub: {key, prio, src, vol, say?, cooldown, cool?, max_sec}.
 * cool: what the cooldown counts, when it isn't the event (a player's own sound).
 * opts.force: a preview (ignores mute, cooldown and priority). Returns true if it played.
 */
export function play(snd, opts = {}) {
  if (!snd || (!snd.src && !snd.say)) return false;
  const t = performance.now(), cool = snd.cool || snd.key;
  if (!opts.force) {
    if (prefs.muted || !unlocked()) return false;
    const last = lastByKey.get(cool);
    if (last != null && t - last < (snd.cooldown ?? 3) * 1000) return false;
    const busy = current && (current.el ? !current.el.paused && !current.el.ended : t - current.startedAt < 3000);
    if (busy && (snd.prio ?? 0) <= current.prio && t - current.startedAt < DROP_WINDOW_MS) return false;
  }
  stop();
  lastByKey.set(cool, t);
  const vol = opts.force ? (snd.vol ?? 0.8) : clampVol(snd.vol ?? 0.8);
  const entry = { key: snd.key, prio: snd.prio ?? 0, el: null, startedAt: t, timer: null, vol: snd.vol ?? 0.8 };
  current = entry;
  if (!snd.src) {
    speak(snd.say, vol);
    return true;
  }
  const el = player;
  el.src = snd.src;
  el.volume = vol;
  entry.el = el;
  el.onended = () => { if (current === entry) { clearTimeout(entry.timer); speak(snd.say, vol); } };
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
