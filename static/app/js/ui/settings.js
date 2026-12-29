// "TV & race settings" dialog (desktop gear). Edits a draft; Save sends it to the hub,
// which validates it and pushes it to every screen within a second.
// Two tabs: "TV & race" and "Sounds". In Sounds, the event -> sound choices are part of the
// draft (saved with Save); the library (upload, rename, delete) is saved on the hub at once.

import { state, actions } from "../store.js";
import { esc } from "../format.js";
import { patch } from "./dom.js";
import { icon } from "./icons.js";
import { play, stop, measure } from "../audio.js";

const SCENES = {
  race: { name: "The Race", desc: "Campaign lanes for every player" },
  endgame: { name: "Endgame", desc: "One card per player who is mapping" },
  night: { name: "The Night so far", desc: "Act splits and tonight’s records" },
};
const DEFAULTS = {
  tv: { scenes: [{ id: "race", on: true, sec: 40 }, { id: "endgame", on: true, sec: 30 }, { id: "night", on: true, sec: 20 }], skip_empty: true },
  takeover: { sec: 10, boss_start: true, boss_death: true, map_death: true, map_death_tier: 14, act_first: true, levels_on: true, levels: [90, 95, 100], campaign_done: true, every_death: false },
  ticker: { count: 3 },
  clock: { mode: "shared", pause_away: true, silence_min: 20 },
};
const SOUND_DEFAULTS = { quiet: false, cooldown: 3, map_tier: 16, events: {} };
const MAX_FILE = 2 * 1024 * 1024;
// What the voice says in a preview (the real line names the player and the act/boss/map).
const SAMPLE = {
  act_first: "Kolby finished act 3 first", act_record: "Kolby set a new record on act 3",
  act_together: "Kolby and Mira finished act 3 together", act_done: "Kolby finished act 3",
  campaign_win: "Kolby finished the campaign first!", campaign_done: "Kolby finished the campaign, place 2",
  level_milestone: "Kolby is now level 90", level_any: "Kolby is now level 12",
  death_boss: "Kolby died fighting The Maven", death_map: "Kolby died in a tier 16 map", death: "Kolby died",
  boss_uber: "Kolby is fighting Uber Sirus", boss_start: "Kolby is fighting Sirus",
  map_start: "Kolby entered Crimson Temple, tier 16", new_char: "Kolby started a new character",
  player_join: "Kolby joined", player_leave: "Kolby left", race_start: "The race has started",
};

let dlg = null, draft = null, opener = null;
const ui = {
  raceAuto: true, levelsText: "", resetArmed: false, error: "", busy: false, dragFrom: null,
  tab: "tv", note: "", uploading: false, uploadFor: null, renaming: null, delArmed: null, dropping: false,
};
const durations = new Map();   // sound url -> seconds (measured by the browser), null = unknown
let fileInput = null;

const clone = (o) => JSON.parse(JSON.stringify(o));

function loop() {
  const s = draft.tv.scenes.filter((x) => x.on).reduce((a, x) => a + (Number(x.sec) || 0), 0);
  const m = Math.floor(s / 60), r = s % 60;
  return m ? `${m} min${r ? ` ${r} s` : ""}` : `${r} s`;
}

function check(key, label, help = "") {
  return `<label class="check-row">
    <input type="checkbox" data-bind="takeover.${key}" ${draft.takeover[key] ? "checked" : ""} data-key="tk:${key}">
    <span>${label}${help ? ` <span class="muted small">${help}</span>` : ""}</span></label>`;
}

function body() {
  const scenes = draft.tv.scenes.map((s, i) => {
    const meta = SCENES[s.id];
    return `
    <div class="scene-row ${ui.dragFrom === i ? "is-dragging" : ""}" draggable="true" data-index="${i}">
      <button type="button" class="grip" data-action="grip" data-index="${i}" data-key="grip:${s.id}"
        aria-label="Move ${meta.name}: arrow keys move it up or down">${icon("grip", 18)}</button>
      <input type="checkbox" id="sc-${s.id}" data-bind="scene.on" data-index="${i}" ${s.on ? "checked" : ""} data-key="on:${s.id}">
      <label for="sc-${s.id}" class="scene-text"><span class="scene-name">${meta.name}</span><span class="muted small">${meta.desc}</span></label>
      <label class="scene-sec muted"><input type="number" min="5" max="600" step="5" value="${s.sec}"
        data-bind="scene.sec" data-index="${i}" data-key="sec:${s.id}" aria-label="${meta.name} duration in seconds"> seconds</label>
    </div>`;
  }).join("");
  return `
  <header class="dlg-head">
    ${icon("tv", 22, "var(--gold)")}
    <h2 id="set-title" class="dlg-title dlg-title-row">TV &amp; race settings</h2>
    <button type="button" class="btn btn-icon btn-ghost" data-action="close" aria-label="Close settings">${icon("close", 18, "currentColor", 2.2)}</button>
  </header>
  <div class="set-tabs" role="tablist" aria-label="Settings pages">
    <button type="button" role="tab" class="set-tab" id="tab-tv" aria-controls="set-panel" aria-selected="${ui.tab === "tv"}" data-action="tab" data-tab="tv" data-key="tab:tv">${icon("tv", 18)} TV &amp; race</button>
    <button type="button" role="tab" class="set-tab" id="tab-sounds" aria-controls="set-panel" aria-selected="${ui.tab === "sounds"}" data-action="tab" data-tab="sounds" data-key="tab:sounds">${icon(draft.sounds.quiet ? "speaker-off" : "speaker", 18)} Sounds</button>
  </div>
  <div class="dlg-body settings-body ${ui.dropping ? "is-drop" : ""}" id="set-panel" role="tabpanel" aria-labelledby="tab-${ui.tab}">
    ${ui.tab === "sounds" ? soundsBody() : tvBody(scenes)}
    ${ui.error ? `<p class="form-error" role="alert">${esc(ui.error)}</p>` : ""}
  </div>
  <footer class="dlg-foot">
    <span class="muted small grow">Saved on the hub — every TV on the network updates within a second.</span>
    <button type="button" class="btn btn-ghost" data-action="close">Cancel</button>
    <button type="button" class="btn btn-primary" data-action="save" data-key="save" ${ui.busy ? "disabled" : ""}>Save</button>
  </footer>`;
}

function tvBody(scenes) {
  return `
    <section aria-labelledby="s-rot" class="set-section">
      <div class="set-head"><h3 id="s-rot" class="set-title">TV rotation</h3><span class="muted">One loop: <b class="loop">${loop()}</b></span></div>
      <p class="muted small">Scenes play top to bottom, then repeat. Drag to reorder, or use the handle with the arrow keys.</p>
      <div class="scene-list">${scenes}</div>
      <label class="check-row">
        <input type="checkbox" data-bind="tv.skip_empty" ${draft.tv.skip_empty ? "checked" : ""} data-key="skip">
        <span><b>Skip a scene when nobody is in it</b><br><span class="muted small">e.g. no Endgame scene until someone starts mapping.</span></span>
      </label>
    </section>

    <section aria-labelledby="s-take" class="set-section">
      <h3 id="s-take" class="set-title">Takeover moments</h3>
      <p class="muted small">A full-screen moment interrupts the rotation, then it picks up where it left off. Moments that happen together are queued.</p>
      <label class="inline-field">Show each moment for
        <input type="number" min="3" max="60" value="${draft.takeover.sec}" data-bind="takeover.sec" data-key="tk:sec"> seconds</label>
      <div class="check-list">
        ${check("boss_start", "Boss fight starts")}
        ${check("boss_death", "Death in a boss fight")}
        <div class="check-row">
          <input type="checkbox" id="tk-mapdeath" data-bind="takeover.map_death" ${draft.takeover.map_death ? "checked" : ""} data-key="tk:map_death">
          <label for="tk-mapdeath">Death in a map of tier</label>
          <input type="number" min="1" max="17" value="${draft.takeover.map_death_tier}" data-bind="takeover.map_death_tier" data-key="tk:tier" aria-label="Minimum map tier" class="small-num">
          <span>or higher</span>
        </div>
        ${check("act_first", "First player to reach each act", "(per-player clock: each new fastest time to an act)")}
        <div class="check-row">
          <input type="checkbox" id="tk-lvl" data-bind="takeover.levels_on" ${draft.takeover.levels_on ? "checked" : ""} data-key="tk:levels_on">
          <label for="tk-lvl">Level milestones</label>
          <input type="text" value="${esc(ui.levelsText)}" data-bind="levels" data-key="tk:levels" aria-label="Milestone levels, comma separated" class="levels-input">
        </div>
        ${check("campaign_done", "Campaign finished")}
        ${check("every_death", "Every death", "(noisy in the campaign)")}
      </div>
    </section>

    <section aria-labelledby="s-tick" class="set-section">
      <h3 id="s-tick" class="set-title">Ticker</h3>
      <label class="inline-field">Show the last
        <input type="number" min="0" max="5" value="${draft.ticker.count}" data-bind="ticker.count" data-key="tick"> highlights at the bottom of the TV
        <span class="muted small">(0 hides it)</span></label>
    </section>

    <section aria-labelledby="s-race" class="set-section">
      <h3 id="s-race" class="set-title">Race</h3>
      <fieldset class="clock-modes">
        <legend class="field-label">Game</legend>
        ${(state.games.length ? state.games : [{ id: "poe1", name: "Path of Exile" }]).map((g) => `
        <label class="radio-row ${draft.game === g.id ? "is-checked" : ""}">
          <input type="radio" name="race-game" value="${esc(g.id)}" data-bind="game" ${draft.game === g.id ? "checked" : ""} data-key="game:${esc(g.id)}">
          <span><b>${esc(g.name)}</b><br><span class="muted small">${g.id === "poe2"
            ? `${g.acts} acts. Agents reading a Path of Exile log are shown but not raced.`
            : "10 acts. Agents reading a Path of Exile 2 log are shown but not raced."}</span></span>
        </label>`).join("")}
        ${draft.game !== (state.settings?.game || "poe1") ? `<p class="notice-inline small">${icon("warn", 16, "var(--boss)")} Changing the game changes the acts and zones on every screen. Start a new race after saving (Race ▾ → Reset).</p>` : ""}
      </fieldset>
      <fieldset class="clock-modes">
        <legend class="field-label">Race clock</legend>
        <label class="radio-row ${draft.clock.mode === "shared" ? "is-checked" : ""}">
          <input type="radio" name="clock-mode" value="shared" data-bind="clock.mode" ${draft.clock.mode === "shared" ? "checked" : ""} data-key="clock:shared">
          <span><b>Shared</b><br><span class="muted small">One clock for everyone, from the race start. Splits compare who got there first.</span></span>
        </label>
        <label class="radio-row ${draft.clock.mode === "personal" ? "is-checked" : ""}">
          <input type="radio" name="clock-mode" value="personal" data-bind="clock.mode" ${draft.clock.mode === "personal" ? "checked" : ""} data-key="clock:personal">
          <span><b>Per player</b><br><span class="muted small">Each player’s clock starts when their new character enters the first zone (the Twilight Strand, the Riverbank). Splits compare everyone’s own times, so a late start isn’t a handicap.</span></span>
        </label>
      </fieldset>
      <div class="pause-row ${draft.clock.mode === "personal" ? "" : "is-off"}">
        <label class="check-row">
          <input type="checkbox" data-bind="clock.pause_away" ${draft.clock.pause_away ? "checked" : ""} data-key="clock:pause">
          <span><b>Pause when away</b><br><span class="muted small">Per-player clocks don’t count time with the game closed, in AFK mode, or with no game activity for longer than:</span></span>
        </label>
        <label class="inline-field indent"><input type="number" min="2" max="240" value="${draft.clock.silence_min}" data-bind="clock.silence_min" data-key="clock:silence" aria-label="Minutes of no game activity before a clock pauses"> minutes
          <span class="muted small">(a map or boss fight can write nothing for several minutes)</span></label>
      </div>
      <div class="race-row">
        <label class="check-row grow">
          <input type="checkbox" data-bind="raceAuto" ${ui.raceAuto ? "checked" : ""} data-key="race-auto">
          <span><b>Auto start</b><br><span class="muted small">The clock starts when the first player enters Act 1. Untick it to start the clock yourself.</span></span>
        </label>
        <button type="button" class="btn" data-action="start" data-key="race-start">Start race now</button>
      </div>
      <div class="danger-box">
        <div class="grow"><b>Reset race</b><br><span class="small danger-text">Clears the clock, every split, the firsts and the event history. Can’t be undone.</span></div>
        <button type="button" class="btn btn-danger" data-action="reset" data-key="race-reset">${ui.resetArmed ? "Click again to reset" : "Reset…"}</button>
      </div>
    </section>`;
}

// ------------------------------------------------------------------ sounds tab
const lib = () => state.library || { builtin: [], files: [], events: [], total: 0, skipped: [], limits: {} };
const evCfg = (key) => (draft.sounds.events[key] ||= { sound: null, vol: 80, tts: false });
const soundById = (id) => [...lib().builtin, ...lib().files].find((x) => x.id === id);
const mb = (n) => `${(n / 1048576).toFixed(1)} MB`;
const kb = (n) => (n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : mb(n));
const secs = (v) => (v == null ? "" : `${v < 10 ? v.toFixed(1) : Math.round(v)} s`);

function soundOptions(selected) {
  const L = lib();
  const opt = (x) => `<option value="${esc(x.id)}" ${x.id === selected ? "selected" : ""}>${esc(x.name)}</option>`;
  const missing = selected && !soundById(selected) ? `<option value="${esc(selected)}" selected>(missing sound)</option>` : "";
  return `<option value="" ${selected ? "" : "selected"}>— None —</option>${missing}
    <optgroup label="Built-in">${L.builtin.map(opt).join("")}</optgroup>
    ${L.files.length ? `<optgroup label="Your sounds">${L.files.map(opt).join("")}</optgroup>` : ""}
    <option value="__upload">Upload new…</option>`;
}

function eventRow(ev) {
  const e = evCfg(ev.key);
  const off = !e.sound && !e.tts;
  const label = ev.key === "map_start"
    ? `Map started from tier <input type="number" min="1" max="17" value="${draft.sounds.map_tier}" class="small-num" data-bind="snd.map_tier" data-key="snd:map_tier" aria-label="Minimum map tier for the Map started sound">`
    : esc(ev.label);
  return `
    <div class="snd-row ${off ? "is-off" : ""}">
      <div class="snd-text"><span class="snd-name">${label}</span>${ev.help && ev.key !== "map_start" ? `<span class="muted small">${esc(ev.help)}</span>` : ""}</div>
      <select data-bind="snd.sound" data-ev="${ev.key}" data-key="snd:${ev.key}" aria-label="Sound for ${esc(ev.label)}">${soundOptions(e.sound)}</select>
      <button type="button" class="btn btn-icon btn-ghost snd-play" data-action="preview" data-ev="${ev.key}" data-key="prev:${ev.key}" ${off ? "disabled" : ""} aria-label="Preview ${esc(ev.label)}">${icon("play", 16)}</button>
      <input type="range" min="0" max="100" step="5" value="${e.vol}" data-bind="snd.vol" data-ev="${ev.key}" data-key="vol:${ev.key}" aria-label="Volume for ${esc(ev.label)}" title="Volume ${e.vol}%">
      <label class="snd-voice" title="Also read the event out loud (browser voice)"><input type="checkbox" data-bind="snd.tts" data-ev="${ev.key}" data-key="tts:${ev.key}" ${e.tts ? "checked" : ""}> Voice</label>
    </div>`;
}

function libraryRow(x) {
  const used = Object.values(draft.sounds.events).filter((e) => e.sound === x.id).length;
  const d = durations.get(x.url);
  const long = d != null && d > (lib().limits.seconds || 10);
  const name = ui.renaming === x.id
    ? `<input type="text" class="lib-rename" value="${esc(x.name)}" maxlength="60" data-key="ren:${esc(x.id)}" data-id="${esc(x.id)}" aria-label="New name for ${esc(x.name)}">`
    : `<span class="lib-name">${esc(x.name)}</span>`;
  return `
    <div class="lib-row">
      <button type="button" class="btn btn-icon btn-ghost" data-action="lib-play" data-id="${esc(x.id)}" data-key="lp:${esc(x.id)}" aria-label="Play ${esc(x.name)}">${icon("play", 16)}</button>
      ${name}
      <span class="muted small lib-meta">${secs(d)}${long ? ` <span class="warn-text">· cut at ${lib().limits.seconds || 10} s</span>` : ""}</span>
      <span class="muted small lib-meta">${kb(x.size)}</span>
      <span class="small lib-meta ${used ? "" : "muted"}">${used ? `used by ${used}` : "unused"}</span>
      <button type="button" class="btn btn-icon btn-ghost" data-action="lib-rename" data-id="${esc(x.id)}" data-key="lr:${esc(x.id)}" aria-label="Rename ${esc(x.name)}">${icon("edit", 16)}</button>
      <button type="button" class="btn ${ui.delArmed === x.id ? "btn-danger" : "btn-icon btn-ghost"}" data-action="lib-delete" data-id="${esc(x.id)}" data-key="ld:${esc(x.id)}" aria-label="Delete ${esc(x.name)}">${ui.delArmed === x.id ? (used ? `Delete? ${used} event${used > 1 ? "s" : ""} go silent` : "Click to delete") : icon("trash", 16)}</button>
    </div>`;
}

function soundsBody() {
  const L = lib(), S = draft.sounds;
  const groups = [];
  for (const ev of L.events) {
    let g = groups.find((x) => x.name === ev.group);
    if (!g) groups.push(g = { name: ev.group, rows: [] });
    g.rows.push(eventRow(ev));
  }
  for (const x of [...L.builtin, ...L.files]) if (!durations.has(x.url)) {
    durations.set(x.url, null);
    measure(x.url).then((d) => { durations.set(x.url, d); if (dlg.open && ui.tab === "sounds") draw(); });
  }
  const lim = L.limits || {};
  return `
    <section aria-labelledby="s-snd" class="set-section">
      <h3 id="s-snd" class="set-title">Sounds</h3>
      <p class="muted small">Sounds play on the TV view, and on any other screen where someone turned them on (the speaker button at the top of the page). On the TV, a sound that comes with a takeover plays when the takeover appears. Click the page once after opening it: browsers keep it silent until then.</p>
      <label class="check-row">
        <input type="checkbox" data-bind="snd.quiet" ${S.quiet ? "checked" : ""} data-key="snd:quiet">
        <span><b>Quiet mode</b><br><span class="muted small">No sound at all, on every screen (e.g. someone is on a call).</span></span>
      </label>
      <label class="inline-field">The same event sounds at most once every
        <input type="number" min="0" max="60" value="${S.cooldown}" data-bind="snd.cooldown" data-key="snd:cooldown"> seconds</label>
    </section>

    <section aria-labelledby="s-sndev" class="set-section ${S.quiet ? "is-quiet" : ""}">
      <h3 id="s-sndev" class="set-title">Events</h3>
      <p class="muted small">One sound at a time: when an event matches several lines (a death in a boss fight is also a death), only the most specific one with a sound plays. <b>Voice</b> also reads the event out loud.</p>
      ${groups.map((g) => `<div class="snd-group"><div class="snd-group-name">${esc(g.name)}</div>${g.rows.join("")}</div>`).join("")}
    </section>

    <section aria-labelledby="s-lib" class="set-section">
      <div class="set-head"><h3 id="s-lib" class="set-title">Library</h3>
        <span class="muted">${L.files.length} sound${L.files.length === 1 ? "" : "s"} · ${mb(L.total || 0)} / ${mb(lim.total || 0)}</span></div>
      <div class="lib-actions">
        <button type="button" class="btn" data-action="upload" data-key="upload" ${ui.uploading ? "disabled" : ""}>${icon("upload", 16)} ${ui.uploading ? "Uploading…" : "Upload…"}</button>
        <button type="button" class="btn btn-ghost" data-action="rescan" data-key="rescan">${icon("refresh", 16)} Rescan folder</button>
        <span class="muted small grow">MP3, WAV or M4A (OGG may not play on a Mac or iPhone). Up to 2 MB each, ${lim.files || 50} sounds; longer than ${lim.seconds || 10} s is cut. Drop files here, or put them in the hub’s <code>sounds</code> folder and click Rescan. Library changes are saved right away.</span>
      </div>
      ${ui.note ? `<p class="snd-note" role="status">${esc(ui.note)}</p>` : ""}
      ${L.skipped?.length ? `<div class="notice">${icon("warn", 18, "var(--boss)")}<div><strong>Skipped in the sounds folder</strong>${L.skipped.map((x) => `<span>${esc(x)}</span>`).join("")}</div></div>` : ""}
      <div class="lib-list">
        ${L.files.length ? L.files.map(libraryRow).join("") : `<p class="muted small lib-empty">No sounds of your own yet. The built-in ones below work out of the box.</p>`}
      </div>
      <div class="lib-builtin"><span class="muted small">Built-in:</span>
        ${L.builtin.map((x) => `<button type="button" class="snd-chip" data-action="lib-play" data-id="${esc(x.id)}" data-key="lp:${esc(x.id)}">${icon("play", 12)} ${esc(x.name)}</button>`).join("")}
      </div>
    </section>`;
}

function preview(key) {
  const e = evCfg(key), src = e.sound ? soundById(e.sound)?.url : null;
  play({ key: "preview", src, vol: e.vol / 100, say: e.tts ? SAMPLE[key] : null, max_sec: lib().limits.seconds || 10 }, { force: true });
}

async function upload(files, forKey = null) {
  const list = [...files];
  if (!list.length) return;
  ui.uploading = true; ui.error = ""; ui.note = ""; draw();
  const notes = [];
  for (const f of list) {
    if (f.size > MAX_FILE) { notes.push(`${f.name}: bigger than 2 MB, not uploaded.`); continue; }
    try {
      const url = URL.createObjectURL(f);
      const d = await measure(url);
      URL.revokeObjectURL(url);
      const id = await actions.uploadSound(f);
      const x = soundById(id);
      if (x) durations.set(x.url, d);
      if (forKey) evCfg(forKey).sound = id;
      notes.push(`${f.name}: added${d != null && d > (lib().limits.seconds || 10) ? ` (${Math.round(d)} s long: it will be cut at ${lib().limits.seconds || 10} s)` : ""}${forKey ? " and chosen. Click Save to keep the choice." : "."}`);
    } catch (err) {
      notes.push(err.message || `${f.name}: couldn’t reach the hub.`);
    }
  }
  ui.uploading = false; ui.note = notes.join(" ");
  if (dlg.open) draw();
}

const draw = () => patch(dlg, body());

function bind(el) {
  const b = el.dataset.bind, i = Number(el.dataset.index);
  const num = () => Number(el.value);
  if (b === "scene.on") draft.tv.scenes[i].on = el.checked;
  else if (b === "scene.sec") draft.tv.scenes[i].sec = Math.max(5, Math.min(600, num() || 30));
  else if (b === "tv.skip_empty") draft.tv.skip_empty = el.checked;
  else if (b === "ticker.count") draft.ticker.count = Math.max(0, Math.min(5, num() || 0));
  else if (b === "raceAuto") ui.raceAuto = el.checked;
  else if (b === "game") { draft.game = el.value; draw(); }
  else if (b === "clock.mode") {
    if (el.checked) draft.clock.mode = el.value;
    for (const r of dlg.querySelectorAll('input[name="clock-mode"]')) r.closest(".radio-row").classList.toggle("is-checked", r.checked);
    dlg.querySelector(".pause-row")?.classList.toggle("is-off", draft.clock.mode !== "personal");
  }
  else if (b === "clock.pause_away") draft.clock.pause_away = el.checked;
  else if (b === "clock.silence_min") draft.clock.silence_min = Math.max(2, Math.min(240, num() || 20));
  else if (b === "levels") ui.levelsText = el.value;
  else if (b === "snd.quiet") { draft.sounds.quiet = el.checked; draw(); }
  else if (b === "snd.cooldown") draft.sounds.cooldown = Math.max(0, Math.min(60, num() || 0));
  else if (b === "snd.map_tier") draft.sounds.map_tier = Math.max(1, Math.min(17, num() || 16));
  else if (b === "snd.vol") { evCfg(el.dataset.ev).vol = num(); el.title = `Volume ${num()}%`; }
  else if (b === "snd.tts") { evCfg(el.dataset.ev).tts = el.checked; draw(); }
  else if (b === "snd.sound") {
    if (el.value === "__upload") {
      el.value = evCfg(el.dataset.ev).sound || "";
      ui.uploadFor = el.dataset.ev;
      fileInput.click();
      return;
    }
    evCfg(el.dataset.ev).sound = el.value || null;
    draw();
  }
  else if (b?.startsWith("takeover.")) {
    const k = b.slice(9);
    draft.takeover[k] = el.type === "checkbox" ? el.checked : num();
  }
}

function move(from, to) {
  const list = draft.tv.scenes;
  if (to < 0 || to >= list.length || from === to) return;
  const [s] = list.splice(from, 1);
  list.splice(to, 0, s);
  draw();
  dlg.querySelector(`[data-key="grip:${s.id}"]`)?.focus();
}

async function save() {
  draft.takeover.levels = ui.levelsText.split(/[,;\s]+/).map(Number).filter((n) => n >= 2 && n <= 100);
  ui.busy = true; ui.error = ""; draw();
  try {
    await actions.saveSettings(draft);
    const wasAuto = state.race.mode !== "manual";
    if (ui.raceAuto !== wasAuto) await actions.race(ui.raceAuto ? "auto" : "manual");
    dlg.close();
  } catch (err) {
    ui.error = `Not saved: ${err.message || "couldn't reach the hub"}`;
  } finally {
    ui.busy = false;
    if (dlg.open) draw();
  }
}

function ensureDialog() {
  if (dlg) return;
  dlg = document.createElement("dialog");
  dlg.className = "dialog settings";
  dlg.setAttribute("aria-labelledby", "set-title");
  document.body.appendChild(dlg);
  dlg.addEventListener("close", () => { stop(); opener?.focus?.(); });
  fileInput = document.createElement("input");
  fileInput.type = "file";
  fileInput.accept = ".mp3,.wav,.m4a,.ogg,audio/*";
  fileInput.multiple = true;
  fileInput.hidden = true;
  document.body.appendChild(fileInput);
  fileInput.addEventListener("change", () => {
    const files = [...fileInput.files], forKey = ui.uploadFor;
    fileInput.value = "";
    ui.uploadFor = null;
    upload(forKey ? files.slice(0, 1) : files, forKey);
  });
  // Values are stored as they're typed or ticked; the dialog isn't redrawn for that
  // (a redraw while focus moves between fields could swallow keystrokes or a click).
  const store = (e) => {
    if (!e.target.dataset.bind) return;
    if (e.type === "input" && (e.target.tagName === "SELECT" || e.target.type === "checkbox")) return;
    bind(e.target);
    const l = dlg.querySelector(".loop");
    if (l) l.textContent = loop();
  };
  dlg.addEventListener("input", store);
  dlg.addEventListener("change", store);
  dlg.addEventListener("click", async (e) => {
    if (e.target === dlg) return dlg.close();
    const a = e.target.closest("[data-action]")?.dataset.action;
    const id = e.target.closest("[data-id]")?.dataset.id;
    if (a !== "lib-delete" && ui.delArmed) { ui.delArmed = null; draw(); }
    if (a === "close") dlg.close();
    else if (a === "tab") { ui.tab = e.target.closest("[data-tab]").dataset.tab; stop(); draw(); dlg.querySelector(".dlg-body").scrollTop = 0; }
    else if (a === "preview") preview(e.target.closest("[data-ev]").dataset.ev);
    else if (a === "lib-play") { const x = soundById(id); if (x) play({ key: "preview", src: x.url, vol: 0.8, max_sec: lib().limits.seconds || 10 }, { force: true }); }
    else if (a === "upload") { ui.uploadFor = null; fileInput.click(); }
    else if (a === "rescan") {
      try { await actions.rescanSounds(); ui.note = "Sounds folder read again."; } catch (err) { ui.error = err.message; }
      draw();
    } else if (a === "lib-rename") {
      ui.renaming = id; draw();
      const inp = dlg.querySelector(".lib-rename");
      inp?.focus(); inp?.select();
    } else if (a === "lib-delete") {
      if (ui.delArmed !== id) { ui.delArmed = id; draw(); return; }
      ui.delArmed = null;
      try {
        await actions.deleteSound(id);
        for (const ev of Object.values(draft.sounds.events)) if (ev.sound === id) ev.sound = null;
      } catch (err) { ui.error = err.message; }
      draw();
    }
    else if (a === "save") save();
    else if (a === "start") {
      if (confirm("Start the race clock now? Splits from before now are ignored.")) {
        try { await actions.race("start"); ui.raceAuto = false; draw(); } catch (err) { ui.error = err.message; draw(); }
      }
    } else if (a === "reset") {
      if (!ui.resetArmed) {
        ui.resetArmed = true; draw();
        setTimeout(() => { if (ui.resetArmed) { ui.resetArmed = false; if (dlg.open) draw(); } }, 5000);
      } else {
        ui.resetArmed = false;
        try { await actions.race("reset_all"); ui.raceAuto = true; dlg.close(); } catch (err) { ui.error = err.message; draw(); }
      }
    }
  });
  dlg.addEventListener("keydown", async (e) => {
    if (e.target.classList?.contains("lib-rename")) {
      if (e.key === "Escape") { e.preventDefault(); ui.renaming = null; draw(); }
      if (e.key !== "Enter") return;
      e.preventDefault();
      try { await actions.renameSound(e.target.dataset.id, e.target.value); } catch (err) { ui.error = err.message; }
      ui.renaming = null; draw();
      return;
    }
    const g = e.target.closest?.(".grip");
    if (!g || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
    e.preventDefault();
    const i = Number(g.dataset.index);
    move(i, i + (e.key === "ArrowUp" ? -1 : 1));
  });
  dlg.addEventListener("dragstart", (e) => {
    const row = e.target.closest?.(".scene-row");
    if (!row) return;
    ui.dragFrom = Number(row.dataset.index);
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", row.dataset.index);
  });
  dlg.addEventListener("dragover", (e) => {
    if (e.target.closest?.(".scene-row")) e.preventDefault();
    else if (ui.tab === "sounds" && e.dataTransfer?.types?.includes("Files")) {
      e.preventDefault();
      if (!ui.dropping) { ui.dropping = true; dlg.querySelector(".dlg-body")?.classList.add("is-drop"); }
    }
  });
  dlg.addEventListener("dragleave", (e) => {
    if (ui.dropping && !dlg.contains(e.relatedTarget)) { ui.dropping = false; dlg.querySelector(".dlg-body")?.classList.remove("is-drop"); }
  });
  dlg.addEventListener("drop", (e) => {
    if (ui.tab === "sounds" && e.dataTransfer?.files?.length) {
      e.preventDefault();
      ui.dropping = false;
      upload(e.dataTransfer.files);
      return;
    }
    const row = e.target.closest?.(".scene-row");
    if (!row || ui.dragFrom == null) return;
    e.preventDefault();
    const from = ui.dragFrom;
    ui.dragFrom = null;
    move(from, Number(row.dataset.index));
  });
  dlg.addEventListener("dragend", () => { ui.dragFrom = null; });
}

export function openSettings(from) {
  ensureDialog();
  opener = from;
  draft = clone(state.settings || DEFAULTS);
  draft.clock = { ...DEFAULTS.clock, ...(draft.clock || {}) };
  draft.game ||= state.game?.id || "poe1";
  draft.sounds = { ...SOUND_DEFAULTS, ...(draft.sounds || {}) };
  draft.sounds.events = { ...(draft.sounds.events || {}) };
  Object.assign(ui, {
    raceAuto: state.race.mode !== "manual", levelsText: (draft.takeover.levels || []).join(", "),
    resetArmed: false, error: "", busy: false, dragFrom: null,
    note: "", uploading: false, uploadFor: null, renaming: null, delArmed: null, dropping: false,
  });
  dlg._html = null;
  draw();
  dlg.showModal();
  dlg.querySelector(".dlg-body input")?.focus();
}
