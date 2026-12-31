// TV view (/tv): a fixed 1920×1080 stage scaled to the screen, so nothing ever scrolls.
//
// Scenes rotate as set in TV & race settings (order, durations, skip empty). A takeover
// moment from the hub pauses the rotation, fills the screen for its duration, then the
// rotation resumes where it left off. Moments arriving together are queued.
//
// The Map scene goes once through the acts with players, and shows events as banners
// instead of takeovers, with the same sounds.
//
// Sounds: always played here (other screens can, see screen-sound.js). A sound that came with a takeover
// plays when that takeover appears; any other sound plays as soon as it arrives.

import { state, onSound } from "../store.js";
import { play, unlocked, audioPrefs, setPrefs, onAudioChange } from "../audio.js";
import { patch } from "../ui/dom.js";
import { icon } from "../ui/icons.js";
import { actLabel } from "../model.js";
import { passStep } from "../map-layout.js";
import {
  loadMaps, preload, mapSec, racers, showing, mapNote, notices, listen, bannersOn, drawNotice, strip, drawMap,
} from "../world-map.js";
import * as S from "../tv/scenes.js";

const W = 1920, H = 1080;
const DEFAULT_SCENES = [{ id: "race", on: true, sec: 40 }, { id: "map", on: true, sec: 20 }, { id: "endgame", on: true, sec: 30 }, { id: "night", on: true, sec: 20 }];
const MOMENT_MAX_AGE_MS = 3 * 60 * 1000;   // a moment still queued after this is dropped
const MAX_QUEUE = 3;                        // more waiting than this: the least important are dropped
const MAP_HOLD_MS = 15000;                  // the Map scene waits this long for its last banners
const EXTEND_MS = 5000;                     // a follow-up about the moment on screen keeps it ≥ this long
// Bigger = shown first when several are waiting.
const PRIORITY = { campaign_done: 5, act_first: 4, act_fastest: 4, level: 3, boss_start: 2, boss_death: 2, map_death: 1, death: 0 };

/** Same story = same player(s) and same boss/zone: a newer one replaces the older. */
const topic = (m) => `${(m.players || []).slice(0, 1).join()}|${m.kind.startsWith("boss") ? "boss:" + m.target : m.kind + ":" + (m.target || m.act || m.level || "")}`;

const sched = {
  scene: null,          // current scene id
  startedAt: 0,         // ms when the current scene started (shifted while paused)
  takeover: null,       // {id, until, total}
  pausedAt: 0,
  act: null, actAt: 0,  // Map scene: the act on screen, since when
  mapDone: 0,           // ...ms when every act was shown (0 = not yet)
  mapDrawn: "",         // ...what was last drawn: second, act, banner
  shown: new Set(),     // moment ids already shown
  timer: null,
};

// ------------------------------------------------------------------ sound
const quiet = () => !!state.settings?.sounds?.quiet;
const sounded = new Set();   // moment ids whose sound was played

function soundFor(m) {
  if (!m?.sound || sounded.has(m.id)) return;
  sounded.add(m.id);
  if (!quiet()) play(m.sound);
}

function audioControls() {
  const p = audioPrefs(), q = quiet();
  const needClick = !q && !p.muted && !unlocked();
  const label = q ? "Quiet mode is on (TV &amp; race settings)" : p.muted ? "Sound off" : `Sound ${Math.round(p.volume * 100)}%`;
  return `
    ${needClick ? `<div class="tv-sound-chip" role="status">${icon("speaker-off", 20)} Click anywhere to enable sound</div>` : ""}
    <div class="tv-audio ${q ? "is-quiet" : ""}">
      <button type="button" class="tv-audio-btn" data-action="mute" aria-pressed="${p.muted}" aria-label="${p.muted ? "Turn sound on" : "Mute this TV"}" title="${label}" ${q ? "disabled" : ""}>
        ${icon(p.muted || q ? "speaker-off" : "speaker", 22)}</button>
      <input type="range" min="0" max="100" step="5" value="${Math.round(p.volume * 100)}" aria-label="TV volume" ${q || p.muted ? "disabled" : ""}>
      <span class="tv-audio-label">${label}</span>
    </div>`;
}

function drawAudio() {
  const el = document.querySelector(".tv-audio-slot");
  if (!el) return;
  const a = document.activeElement;
  if (a?.type === "range" && el.contains(a)) {        // dragging the slider: don't rebuild it
    const l = el.querySelector(".tv-audio-label");
    if (l) l.textContent = `Sound ${Math.round(audioPrefs().volume * 100)}%`;
    return;
  }
  patch(el, audioControls());
}
let wired = false;   // store/audio listeners, once per page

// ------------------------------------------------------------------ scaling & comfort
export function fitStage() {
  const stage = document.querySelector(".tv-stage");
  if (!stage) return;
  const scale = Math.min(innerWidth / W, innerHeight / H);
  stage.style.transform = `translate(${(innerWidth - W * scale) / 2}px, ${(innerHeight - H * scale) / 2}px) scale(${scale})`;
}
addEventListener("resize", fitStage);

let idleTimer = null;
function wakeCursor() {
  document.body.classList.remove("tv-idle");
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => document.body.classList.add("tv-idle"), 3000);
}

function toggleFullscreen() {
  if (document.fullscreenElement) document.exitFullscreen?.();
  else document.documentElement.requestFullscreen?.().catch(() => {});
}

// ------------------------------------------------------------------ rotation
function rotation() {
  const cfg = state.settings?.tv || { scenes: DEFAULT_SCENES, skip_empty: true };
  let scenes = cfg.scenes.filter((s) => s.on && S.sceneExists(s.id));
  if (cfg.skip_empty) scenes = scenes.filter((s) => S.sceneHasContent(s.id));
  return scenes.length ? scenes : [{ id: "race", on: true, sec: 30 }];
}

function enter(id) {
  Object.assign(sched, { scene: id, startedAt: performance.now(), act: null, mapDone: 0, mapDrawn: "" });
  notices.clear();
}

function current(scenes) {
  let s = scenes.find((x) => x.id === sched.scene);
  if (!s) {                                   // scene switched off or now empty: next one
    s = scenes[0];
    enter(s.id);
  }
  return s;
}

function advance(scenes) {
  const i = scenes.findIndex((x) => x.id === sched.scene);
  enter(scenes[(i + 1) % scenes.length].id);
}

/** How far through the current scene (0..1). */
function progress(s, t) {
  if (s.id !== "map") return (t - sched.startedAt) / (s.sec * 1000);
  const { acts } = showing(racers());
  return (acts.filter((a) => a < sched.act).length + Math.min(1, (t - sched.actAt) / 1000 / mapSec())) / acts.length;
}

/** The Map scene's turn: next act, banners. Returns true when the scene is over. */
function mapTick(t) {
  const { acts } = showing(racers());
  const step = passStep(acts, sched.act, (t - sched.actAt) / 1000, mapSec());
  if (step.next) Object.assign(sched, { act: step.act, actAt: t, mapDone: 0 });
  preload(acts.find((a) => a > sched.act) ?? acts[0]);
  const news = notices.tick(t);
  if (step.done) {                            // let the last banners finish
    sched.mapDone ||= t;
    if (!notices.busy || t - sched.mapDone >= MAP_HOLD_MS) return true;
  }
  const what = `${Math.floor(t / 1000)}|${sched.act}|${news?.id}`;
  if (what !== sched.mapDrawn) { sched.mapDrawn = what; draw(); }
  return false;
}

function drawFill(s) {
  const fill = document.querySelector(`.tv-nav-fill[data-scene="${s.id}"]`);
  if (fill) fill.style.width = `${Math.min(100, 100 * progress(s, performance.now())).toFixed(1)}%`;
}

/** Waiting moments, newest per topic, most important first (at most MAX_QUEUE). */
function queue() {
  const fresh = Date.now() - MOMENT_MAX_AGE_MS;
  const latest = new Map();
  for (const m of state.moments) {
    if (sched.shown.has(m.id) || m.receivedAt < fresh) continue;
    const k = topic(m), prev = latest.get(k);
    if (prev) sched.shown.add(prev.id);       // superseded: never shown
    latest.set(k, m);
  }
  const q = [...latest.values()].sort((a, b) => (PRIORITY[b.kind] ?? 0) - (PRIORITY[a.kind] ?? 0) || a.receivedAt - b.receivedAt);
  for (const m of q.slice(MAX_QUEUE)) sched.shown.add(m.id);
  return q.slice(0, MAX_QUEUE);
}

function tick() {
  const t = performance.now();
  const scenes = rotation();
  if (sched.takeover) {
    // A follow-up about what's on screen (e.g. a death in the same boss fight) replaces it.
    const showing = state.moments.find((x) => x.id === sched.takeover.id);
    const follow = showing && queue().find((x) => topic(x) === topic(showing));
    if (follow) {
      sched.shown.add(follow.id);
      soundFor(follow);
      sched.takeover.id = follow.id;
      sched.takeover.until = Math.max(sched.takeover.until, t + EXTEND_MS);
      sched.takeover.total = sched.takeover.until - t;
      draw();
      return;
    }
    if (t >= sched.takeover.until) {
      sched.startedAt += t - sched.pausedAt;  // resume where the rotation stopped
      sched.actAt += t - sched.pausedAt;
      sched.takeover = null;
      draw();
    } else {
      drawTakeoverFooter();
    }
    return;
  }
  const onMap = current(scenes).id === "map";
  if (onMap && bannersOn()) {                 // banners instead of takeovers, same sounds
    for (const m of state.moments) if (!sched.shown.has(m.id)) { sched.shown.add(m.id); soundFor(m); }
  }
  const m = queue()[0];
  if (m) {
    sched.shown.add(m.id);
    const total = (m.sec || state.settings?.takeover?.sec || 10) * 1000;
    sched.takeover = { id: m.id, until: t + total, total };
    sched.pausedAt = t;
    soundFor(m);
    draw();
    return;
  }
  const s = current(scenes);
  if (onMap ? mapTick(t) : t - sched.startedAt >= s.sec * 1000) {
    advance(scenes);
    draw();
    return;
  }
  drawFill(s);
}

// ------------------------------------------------------------------ drawing
let regions = null;

function drawTakeoverFooter() {
  const m = state.moments.find((x) => x.id === sched.takeover.id);
  if (!m || !regions) return;
  const left = (sched.takeover.until - performance.now()) / 1000;
  const scenes = rotation();
  const parts = S.moment(m, left, sched.takeover.total / 1000, S.SCENE_TITLES[current(scenes).id]);
  patch(regions.footer, parts.footer);
}

function draw() {
  if (!regions) return;
  const stage = regions.stage;
  drawAudio();
  if (sched.takeover) {
    const m = state.moments.find((x) => x.id === sched.takeover.id);
    if (m) {
      const left = (sched.takeover.until - performance.now()) / 1000;
      const parts = S.moment(m, left, sched.takeover.total / 1000, S.SCENE_TITLES[current(rotation()).id]);
      stage.classList.add("is-moment");
      stage.classList.remove("is-map");
      stage.style.setProperty("--mc", state.players[m.players?.[0]]?.color || "#d8a94a");
      patch(regions.header, parts.header);
      patch(regions.main, parts.main);
      patch(regions.footer, parts.footer);
      return;
    }
    sched.takeover = null;
  }
  stage.classList.remove("is-moment");
  const scenes = rotation();
  const s = current(scenes);
  stage.classList.toggle("is-map", s.id === "map");
  const nav = scenes.map((x) => ({ id: x.id, current: x.id === s.id }));
  if (s.id === "map") {
    drawMapScene(nav);
    drawFill(s);
    return;
  }
  patch(regions.header, S.header(S.SCENE_TITLES[s.id], nav));
  patch(regions.main, S[s.id]());
  patch(regions.footer, S.ticker(state.settings?.ticker?.count ?? 3));
  drawFill(s);
}

/** The Map scene fills the stage: its own slim header, the map, the players. */
function drawMapScene(nav) {
  const players = racers(), show = showing(players), main = regions.main;
  if (sched.act == null) Object.assign(sched, { act: show.acts[0], actAt: performance.now() });
  patch(regions.header, "");
  patch(regions.footer, "");
  patch(main, S.map(nav));
  const slot = (n) => main.querySelector(`[data-slot="${n}"]`), news = notices.current;
  slot("title").textContent = actLabel(sched.act);
  slot("note").textContent = news ? "" : mapNote(sched.act, show.why);
  drawNotice(slot("notice"), news);
  main.firstElementChild.classList.toggle("has-news", !!news);
  patch(slot("strip"), strip(players, sched.act, false));
  drawMap(main.querySelector(".mp-map"), sched.act, players);
}

export function render(root) {
  if (root.dataset.view !== "tv") {
    root.innerHTML = `
    <div class="tv-viewport">
      <div class="tv-stage"><div class="tv-region" data-r="header"></div><main class="tv-main"></main><div class="tv-region" data-r="footer"></div></div>
      <button type="button" class="tv-fs-hint">${icon("expand", 22)} Click anywhere for full screen</button>
      <div class="tv-audio-slot"></div>
    </div>`;
    root.dataset.view = "tv";
    const stage = root.querySelector(".tv-stage");
    regions = { stage, header: stage.querySelector('[data-r="header"]'), main: stage.querySelector(".tv-main"), footer: stage.querySelector('[data-r="footer"]') };
    const audioSlot = root.querySelector(".tv-audio-slot");
    // The sound controls don't toggle full screen.
    audioSlot.addEventListener("click", (e) => {
      if (e.target.closest(".tv-audio")) e.stopPropagation();
      if (e.target.closest('[data-action="mute"]')) setPrefs({ muted: !audioPrefs().muted });
    });
    audioSlot.addEventListener("input", (e) => {
      if (e.target.type === "range") setPrefs({ volume: Number(e.target.value) / 100 });
    });
    audioSlot.addEventListener("change", (e) => {   // a short beep at the new volume
      if (e.target.type === "range") play({ key: "volume", src: "/static/sounds/blip.wav", vol: audioPrefs().volume, max_sec: 1 }, { force: true });
    });
    if (!wired) {
      wired = true;
      onAudioChange(drawAudio);
      listen(() => root.dataset.view === "tv" && sched.scene === "map" && !sched.takeover);
      onSound((snd) => { if (root.dataset.view === "tv" && !quiet()) play(snd); });
    }
    root.querySelector(".tv-viewport").addEventListener("click", () => {
      toggleFullscreen();
      root.querySelector(".tv-fs-hint")?.remove();
    });
    setTimeout(() => root.querySelector(".tv-fs-hint")?.classList.add("is-hidden"), 6000);
    addEventListener("pointermove", wakeCursor);
    wakeCursor();
    enter(null);
    loadMaps();
    // Moments that came before the TV opened aren't replayed.
    for (const m of state.moments) { sched.shown.add(m.id); sounded.add(m.id); }
    clearInterval(sched.timer);
    sched.timer = setInterval(() => { if (root.dataset.view === "tv") tick(); }, 250);
  }
  draw();
  fitStage();
}
