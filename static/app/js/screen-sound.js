// "Play sounds on this screen": race sounds on the dashboard, player and guide pages, for
// players without the TV (online mode). Off until switched on; the choice stays in this
// browser. The TV view plays its own sounds (views/tv.js).
//
// A sound that comes with a TV takeover plays right away here: nothing on this screen waits
// for the takeover.

import { state, playerList, subscribe, onSound, onMoment } from "./store.js";
import { play, unlocked, audioPrefs, onAudioChange, useAudio } from "./audio.js";
import { SoundTabs } from "./tabs.js";

const isTv = () => document.body.classList.contains("view-tv");
export const isQuiet = () => !!state.settings?.sounds?.quiet;

const channel = "BroadcastChannel" in window ? new BroadcastChannel("poe-sound") : null;
const tabs = new SoundTabs({
  id: Math.random().toString(36).slice(2), opened: Date.now(),
  post: (msg) => channel?.postMessage(msg),
});

const listeners = new Set();
/** Called when anything the sound button shows may have changed. */
export const onScreenSound = (fn) => { listeners.add(fn); return () => listeners.delete(fn); };

/** What the button shows: {on, volume, who ("" = everyone's events), players, quiet, locked, elsewhere: null | "tv" | "tab"}. */
export function screenSound() {
  const p = audioPrefs(), other = tabs.leader();
  return { on: !p.muted, volume: p.volume, who: p.who || "", players: playerList().map((x) => x.name), quiet: isQuiet(), locked: !unlocked(),
    elsewhere: other ? (other.tv ? "tv" : "tab") : null };
}

function refresh() {
  tabs.update({ tv: isTv(), can: !audioPrefs().muted && unlocked() && state.connected && !isQuiet() });
  for (const fn of listeners) fn();
}

/** The view on screen changed (main.js). */
export function setSoundView(view) {
  useAudio(view === "tv" ? "tv" : "screen");
  refresh();
}

/** "Whose events": everyone's, or only one player's. An event about nobody in particular
 *  (the race start) always counts. */
function wanted(snd) {
  const who = audioPrefs().who;
  return !who || !snd.players?.length || snd.players.includes(who);
}

const heard = new Set();   // takeovers whose sound was handled (an update repeats the sound)
function arrived(snd) {
  const mine = tabs.claim();
  if (mine && !isTv() && wanted(snd)) play(snd);
}
onSound(arrived);
onMoment((m) => {
  const key = `${m.id}:${m.sound?.ts}`;
  if (!m.sound || heard.has(key)) return;
  heard.add(key);
  arrived(m.sound);
});

if (channel) channel.onmessage = (e) => { tabs.receive(e.data); for (const fn of listeners) fn(); };
addEventListener("pagehide", () => tabs.say("bye"));
addEventListener("pageshow", (e) => { if (e.persisted) tabs.say("who"); });   // back from the browser's page cache
onAudioChange(refresh);
subscribe(refresh);
tabs.say("who");
