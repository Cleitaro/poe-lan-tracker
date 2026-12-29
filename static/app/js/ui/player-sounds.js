// One player's own sounds (button on their page). Each event has everyone's sound until
// something else is chosen. Edits a draft; Save sends this player's choices only, so two
// players can edit theirs at the same time.

import { state, actions } from "../store.js";
import { esc } from "../format.js";
import { patchDialog } from "./dom.js";
import { icon } from "./icons.js";
import { sigilSvg } from "../sigils.js";
import { play, stop } from "../audio.js";
import { SAMPLE, lib, soundById, soundOptions, eventGroups, uploadSounds, soundFileInput, maxSeconds } from "./sound-parts.js";

const SAME = "__same";
let dlg = null, fileInput = null, opener = null;
let name = "", draft = {};   // event key -> {sound, vol, tts}, only the ones the player set
const ui = { note: "", error: "", busy: false, uploadFor: null };

const everyones = (key) => state.settings?.sounds?.events?.[key] || { sound: null, vol: 80, tts: false };
/** The player's own choice for an event, made from everyone's the first time. */
const ownCfg = (key) => (draft[key] ||= { ...everyones(key) });

function describe(e) {
  const s = e.sound ? soundById(e.sound)?.name : null;
  return [s, e.tts && "voice"].filter(Boolean).join(" + ") || "no sound";
}

function row(ev) {
  const own = draft[ev.key], e = own || everyones(ev.key), silent = !e.sound && !e.tts;
  const label = ev.key === "map_start" ? `Map started from tier ${state.settings?.sounds?.map_tier ?? 16}` : ev.label;
  // A sound deleted meanwhile is the same as everyone's again.
  const gone = own?.sound && !soundById(own.sound);
  const first = `<option value="${SAME}" ${!own || gone ? "selected" : ""}>Everyone’s: ${esc(describe(everyones(ev.key)))}</option>
    <option value="" ${own && !own.sound ? "selected" : ""}>${own?.tts ? "No sound, voice only" : "No sound"}</option>`;
  return `
    <div class="snd-row ${own ? "" : "is-same"}">
      <div class="snd-text"><span class="snd-name">${esc(label)}</span>${ev.help && ev.key !== "map_start" ? `<span class="muted small">${esc(ev.help)}</span>` : ""}</div>
      <select data-bind="sound" data-ev="${ev.key}" data-key="own:${ev.key}" aria-label="Sound for ${esc(ev.label)}">${soundOptions(own?.sound, first)}</select>
      <button type="button" class="btn btn-icon btn-ghost snd-play" data-action="preview" data-ev="${ev.key}" data-key="ownp:${ev.key}" ${silent ? "disabled" : ""} aria-label="Preview ${esc(ev.label)}">${icon("play", 16)}</button>
      <input type="range" min="0" max="100" step="5" value="${e.vol}" data-bind="vol" data-ev="${ev.key}" data-key="ownv:${ev.key}" ${own ? "" : "disabled"} aria-label="Volume for ${esc(ev.label)}" title="Volume ${e.vol}%">
      <label class="snd-voice" title="Also read the event out loud (browser voice)"><input type="checkbox" data-bind="tts" data-ev="${ev.key}" data-key="ownt:${ev.key}" ${e.tts ? "checked" : ""} ${own ? "" : "disabled"}> Voice</label>
    </div>`;
}

function body() {
  const p = state.players[name], n = Object.keys(draft).length;
  return `
  <header class="dlg-head">
    ${p ? sigilSvg(p, 26) : ""}
    <h2 id="own-title" class="dlg-title dlg-title-row">${esc(name)}’s sounds</h2>
    <button type="button" class="btn btn-icon btn-ghost" data-action="close" aria-label="Close">${icon("close", 18, "currentColor", 2.2)}</button>
  </header>
  <div class="dlg-body">
    <p class="muted small own-intro">Every screen plays these when something happens to ${esc(name)}. Your own sound also replaces everyone’s more specific ones: with only “Death” set, a death in a boss fight plays it too.</p>
    ${state.settings?.sounds?.quiet ? `<div class="notice">${icon("speaker-off", 18, "var(--boss)")}<div><strong>Quiet mode is on</strong><span>No screen plays any sound until it is turned off in the TV &amp; race settings.</span></div></div>` : ""}
    ${ui.note ? `<p class="snd-note" role="status">${esc(ui.note)}</p>` : ""}
    <div class="set-section">${eventGroups(lib().events.filter((ev) => ev.own), row)}</div>
    <p class="muted small own-intro">Events shared by several players (an act finished together, the race start) use everyone’s sounds. Uploads go in the hub’s library: MP3, WAV or M4A, up to 2 MB, cut at ${maxSeconds()} s.</p>
    ${ui.error ? `<p class="form-error" role="alert">${esc(ui.error)}</p>` : ""}
  </div>
  <footer class="dlg-foot own-foot">
    <button type="button" class="btn btn-ghost" data-action="clear" data-key="own-clear" ${n ? "" : "disabled"}>Use everyone’s</button>
    <span class="grow"></span>
    <button type="button" class="btn btn-ghost" data-action="close">Cancel</button>
    <button type="button" class="btn btn-primary" data-action="save" data-key="own-save" ${ui.busy ? "disabled" : ""}>Save</button>
  </footer>`;
}
const draw = () => { if (dlg.open) patchDialog(dlg, body()); };

function preview(key) {
  const e = draft[key] || everyones(key);
  play({ key: "preview", src: e.sound ? soundById(e.sound)?.url : null, vol: e.vol / 100, max_sec: maxSeconds(),
    say: e.tts ? SAMPLE[key]?.replaceAll("Kolby", name) : null }, { force: true });
}

async function save() {
  ui.busy = true; ui.error = ""; draw();
  try {
    await actions.savePlayerSounds(name, draft);
    dlg.close();
  } catch (err) {
    ui.error = `Not saved: ${err.message || "couldn’t reach the hub"}`;
  } finally {
    ui.busy = false;
    draw();
  }
}

function store(e) {
  const { bind, ev } = e.target.dataset;
  if (bind === "vol") { ownCfg(ev).vol = Number(e.target.value); e.target.title = `Volume ${e.target.value}%`; return; }
  if (e.type !== "change") return;
  if (bind === "tts") ownCfg(ev).tts = e.target.checked;
  else if (bind === "sound") {
    const v = e.target.value;
    if (v === "__upload") {
      dlg._html = null;             // put the list back on the current choice
      ui.uploadFor = ev;
      fileInput.click();
    } else if (v === SAME) delete draft[ev];
    else {
      ownCfg(ev).sound = v || null;
      if (!v) draft[ev].tts = false;
    }
  } else return;
  draw();
}

function ensureDialog() {
  if (dlg) return;
  dlg = document.createElement("dialog");
  dlg.className = "dialog settings";
  dlg.setAttribute("aria-labelledby", "own-title");
  document.body.appendChild(dlg);
  fileInput = soundFileInput(false, async (files) => {
    const key = ui.uploadFor, who = name;
    ui.note = "Uploading…"; draw();
    ui.note = await uploadSounds(files, (id) => { if (name === who) ownCfg(key).sound = id; });
    draw();
  });
  dlg.addEventListener("close", () => { stop(); opener?.focus?.(); });
  dlg.addEventListener("input", store);
  dlg.addEventListener("change", store);
  dlg.addEventListener("click", (e) => {
    if (e.target === dlg) return dlg.close();
    const b = e.target.closest("[data-action]"), a = b?.dataset.action;
    if (a === "close") dlg.close();
    else if (a === "preview") preview(b.dataset.ev);
    else if (a === "clear") { draft = {}; draw(); }
    else if (a === "save") save();
  });
}

export function openPlayerSounds(player, from) {
  ensureDialog();
  opener = from;
  name = player;
  draft = JSON.parse(JSON.stringify(state.playerSounds[player] || {}));
  Object.assign(ui, { note: "", error: "", busy: false, uploadFor: null });
  dlg._html = null;
  dlg.showModal();
  draw();
  dlg.querySelector(".dlg-body").scrollTop = 0;
}
