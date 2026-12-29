// Leveling guide editor (/guide/edit?player=<name>), from any desktop.
//
// Pick a player, then one of their builds (or make one: empty, or a copy of anyone's
// build), then an act, and add 2-3 pictures with a caption: paste a screenshot (Ctrl+V),
// drop files, or upload. Every change is saved on the hub right away and the viewer
// updates within a second. The viewer shows the build the player follows ("Follow this
// build"). The first picture of an act gets the biggest spot, so put the passive tree first.
// Export saves a build as a .zip; Import adds one (e.g. from a friend, or from home).

import { state, playerList, guideFor, buildsOf, buildById, actions } from "../store.js";
import { esc } from "../format.js";
import { sigilSvg } from "../sigils.js";
import { navigate, guideHref, guideEditHref } from "../router.js";
import { patch } from "../ui/dom.js";
import { icon } from "../ui/icons.js";
import { guideAct } from "./guide.js";
import { gameProfile, gameShort } from "../model.js";

// Act tabs follow the build's game (PoE 1: 10 acts, PoE 2: 6); a new build is for the race's game.
const gameOf = (b) => gameProfile(b?.game || ui.nbGame || state.game.id);
const actsOf = (b) => Array.from({ length: gameOf(b).acts }, (_, i) => i + 1);
const actName = (b, a) => gameOf(b).labels?.[a] || `Act ${a}`;
const MAX_FILE = 5 * 1024 * 1024;
const ui = {
  player: null, build: null, act: 1, busy: false, note: "", error: "", armed: null, dropping: false,
  newName: "", newOpen: false, nbName: "", nbFrom: "", nbGame: "",
};

const limits = () => state.guides.limits || {};
const perAct = () => limits().per_act || 6;
const actsCopy = (b) => JSON.parse(JSON.stringify(b?.acts || {}));
const current = () => buildById(ui.build);

function names() {
  const list = playerList().map((p) => p.name);
  for (const b of state.guides.builds) if (!list.includes(b.owner)) list.push(b.owner);
  if (ui.player && !list.includes(ui.player)) list.push(ui.player);
  return list;
}

// ------------------------------------------------------------------ html
function sidebar() {
  const rows = names().map((n) => {
    const p = state.players[n], mine = buildsOf(n), b = guideFor(n);
    const pages = b ? Object.keys(b.acts).length : 0;
    const count = mine.length > 1 ? `${mine.length} builds` : mine.length ? `${pages}/${gameOf(b).acts}` : "—";
    return `<li><button type="button" class="ge-player ${n === ui.player ? "is-on" : ""}" data-player="${esc(n)}" data-key="pl:${esc(n)}" ${n === ui.player ? 'aria-current="true"' : ""}>
      ${p ? sigilSvg(p, 20) : icon("book", 18)}
      <span class="ge-player-name">${esc(n)}</span>
      <span class="muted small">${count}</span></button></li>`;
  }).join("");
  return `
  <h2 class="ge-side-title">Players</h2>
  ${rows ? `<ul class="ge-players">${rows}</ul>` : `<p class="muted small">No players connected yet.</p>`}
  <form class="ge-new" data-action="new">
    <label class="muted small" for="ge-new-name">Guide for someone not connected yet</label>
    <div class="ge-new-row">
      <input id="ge-new-name" type="text" maxlength="60" placeholder="Player name" value="${esc(ui.newName)}" data-key="new-name" autocomplete="off">
      <button type="submit" class="btn">Add</button>
    </div>
    <span class="muted small">Use the same name as their agent.</span>
  </form>`;
}

function picCard(x, i, n) {
  const key = `${ui.build}:${ui.act}:${i}:${x.img}`;
  return `
  <li class="ge-pic">
    <div class="ge-thumb"><img src="/guides/img/${esc(x.img)}" alt="" decoding="async">${i === 0 && n > 1 ? '<span class="ge-badge">Biggest spot</span>' : ""}</div>
    <input type="text" class="ge-caption" maxlength="80" value="${esc(x.caption)}" placeholder="Caption, e.g. Passive tree"
      data-idx="${i}" data-key="cap:${esc(key)}" aria-label="Caption of picture ${i + 1}">
    <div class="ge-pic-tools">
      <button type="button" class="btn btn-icon btn-ghost" data-move="-1" data-idx="${i}" data-key="ml:${esc(key)}" aria-label="Move picture ${i + 1} earlier" ${i === 0 ? "disabled" : ""}>${icon("arrow-left", 18)}</button>
      <button type="button" class="btn btn-icon btn-ghost" data-move="1" data-idx="${i}" data-key="mr:${esc(key)}" aria-label="Move picture ${i + 1} later" ${i === n - 1 ? "disabled" : ""}>${icon("arrow-right", 18)}</button>
      <span class="grow"></span>
      <button type="button" class="btn ${ui.armed === key ? "btn-danger" : "btn-icon btn-ghost"}" data-remove="${i}" data-arm="${esc(key)}" data-key="rm:${esc(key)}" aria-label="Delete picture ${i + 1}">${ui.armed === key ? "Delete?" : icon("trash", 18)}</button>
    </div>
  </li>`;
}

function newBuildForm() {
  const owners = [...new Set(state.guides.builds.map((b) => b.owner))];
  const groups = owners.map((o) => `<optgroup label="${esc(o)}">${state.guides.builds.filter((b) => b.owner === o)
    .map((b) => `<option value="${esc(b.id)}" ${b.id === ui.nbFrom ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</optgroup>`).join("");
  return `
  <form class="ge-newbuild" data-action="create" aria-label="New build for ${esc(ui.player)}">
    <label class="ge-field"><span class="muted small">Name</span>
      <input type="text" id="nb-name" maxlength="60" placeholder="e.g. RF Juggernaut" value="${esc(ui.nbName)}" data-key="nb-name" autocomplete="off"></label>
    <label class="ge-field"><span class="muted small">Start from</span>
      <select id="nb-from" data-key="nb-from"><option value="" ${ui.nbFrom ? "" : "selected"}>Empty</option>${groups}</select></label>
    <label class="ge-field ge-field-game"><span class="muted small">Game</span>
      <select id="nb-game" data-key="nb-game" ${ui.nbFrom ? "disabled title=\"A copy keeps the game of the build it copies\"" : ""}>${state.games.map((g) =>
        `<option value="${esc(g.id)}" ${g.id === (ui.nbGame || state.game.id) ? "selected" : ""}>${esc(g.name)}</option>`).join("")}</select></label>
    <button type="submit" class="btn btn-primary" data-key="nb-create">Create</button>
    <button type="button" class="btn btn-ghost" data-action="cancel-new">Cancel</button>
    <span class="muted small ge-newbuild-help">Copying a build (yours or a friend’s) gives ${esc(ui.player)} their own copy to change.</span>
  </form>`;
}

function buildBar(b, mine) {
  const followed = b && guideFor(ui.player)?.id === b.id;
  const pick = mine.length > 1 ? `
    <label class="ge-field"><span class="muted small">Build</span>
      <select data-field="pick" data-key="pick-build">${mine.map((x) => `<option value="${esc(x.id)}" ${x.id === b?.id ? "selected" : ""}>${esc(x.name)}${x.game !== state.game.id ? ` (${gameShort(x.game)})` : ""}${guideFor(ui.player)?.id === x.id ? "  ★" : ""}</option>`).join("")}</select></label>` : "";
  const max = limits().builds || 10;
  return `
  <div class="ge-build">
    ${pick}
    ${b ? `<label class="ge-field ge-build-name"><span class="muted small">Build name · ${esc(gameOf(b).name)}</span>
      <input type="text" maxlength="60" value="${esc(b.name)}" data-key="bname:${esc(b.id)}" data-field="name"></label>` : ""}
    ${b ? (followed
      ? `<span class="ge-followed" title="The viewer for ${esc(ui.player)} shows this build">${icon("pin", 16)} Followed by the viewer</span>`
      : `<button type="button" class="btn" data-action="follow" data-key="follow">${icon("pin", 16)} Follow this build</button>`) : ""}
    <span class="grow"></span>
    <button type="button" class="btn" data-action="new-build" data-key="new-build" ${mine.length >= max ? `disabled title="${max} builds at most"` : ""} aria-expanded="${ui.newOpen}">${icon("plus", 16)} New build</button>
    <button type="button" class="btn btn-ghost" data-action="import" data-key="import" ${mine.length >= max || ui.busy ? "disabled" : ""}>${icon("upload", 16)} Import…</button>
    ${b ? `<a class="btn btn-ghost" href="${actions.exportHref(b.id)}" download data-key="export">${icon("download", 16)} Export</a>` : ""}
    <a class="btn btn-ghost" href="${guideHref(ui.player)}" target="_blank" rel="noopener">${icon("external", 16)} Open viewer</a>
    ${b ? `<button type="button" class="btn ${ui.armed === "build" ? "btn-danger" : "btn-ghost"}" data-arm="build" data-action="delete-build" data-key="delb">${ui.armed === "build" ? `Delete “${esc(b.name)}”?` : `${icon("trash", 16)} Delete build`}</button>` : ""}
  </div>
  ${ui.newOpen ? newBuildForm() : ""}`;
}

function main() {
  if (!ui.player) {
    return `<div class="ge-hint">${icon("book", 28)}<p>Pick a player on the left to make their leveling guide.</p>
      <p class="muted small">One page per act with 2–3 pictures (passive tree, gem links…). The viewer follows the act the character has reached.</p></div>`;
  }
  const mine = buildsOf(ui.player), b = current(), acts = b?.acts || {};
  ui.act = Math.min(ui.act, actsOf(b).length);
  const pics = acts[ui.act] || [], here = actName(b, ui.act);
  const p = state.players[ui.player], cur = p && (p.state?.game || "poe1") === gameOf(b).id ? guideAct(p).act : null;
  const prev = [...actsOf(b)].reverse().find((a) => a < ui.act && acts[a]?.length);
  const full = pics.length >= perAct();
  const tabs = actsOf(b).map((a) => `
    <button type="button" role="tab" class="ge-tab ${acts[a]?.length ? "has-page" : ""}" data-tab="${a}" data-key="tab:${a}" aria-selected="${a === ui.act}">
      ${esc(actName(b, a))}${acts[a]?.length ? `<span class="ge-count">${acts[a].length}</span>` : ""}${a === cur ? '<span class="ge-here" title="The character is in this act">●</span>' : ""}</button>`).join("");
  return `
  ${buildBar(b, mine)}
  ${ui.error ? `<p class="form-error" role="alert">${esc(ui.error)}</p>` : ui.note ? `<p class="ge-note" role="status">${esc(ui.note)}</p>` : ""}
  ${!b ? `<p class="ge-note muted">${esc(ui.player)} has no build yet: add a picture below and one is made, or use New build / Import.</p>` : ""}
  <div class="ge-tabs" role="tablist" aria-label="Acts">${tabs}</div>
  <section class="ge-act" role="tabpanel" aria-label="${esc(here)}">
    <div class="ge-drop ${ui.dropping ? "is-drop" : ""} ${full ? "is-full" : ""}">
      ${icon("upload", 22)}
      <div><b>${full ? `${esc(here)} is full (${perAct()} pictures)` : `Add pictures to ${esc(here)}`}</b>
        <span class="muted small">${full ? "Delete one to add another." : "Paste a screenshot (Ctrl+V), drop pictures here, or upload. PNG, JPG, WebP or GIF, up to 5 MB."}</span></div>
      <button type="button" class="btn" data-action="upload" data-key="upload" ${ui.busy || full ? "disabled" : ""}>${ui.busy ? "Working…" : "Upload…"}</button>
    </div>
    ${pics.length ? `<ol class="ge-pics">${pics.map((x, i) => picCard(x, i, pics.length)).join("")}</ol>`
      : `<p class="ge-empty muted">No pictures for ${esc(here)}. ${prev ? `The viewer shows the ${esc(actName(b, prev))} page here.` : "The viewer shows “no page yet”."}</p>`}
  </section>`;
}

// ------------------------------------------------------------------ changes
async function run(fn) {
  ui.error = "";
  try { await fn(); } catch (e) { ui.error = e.message || "Couldn’t reach the hub."; }
  draw();
}

/** The build being edited; made on the fly the first time a picture is added. */
async function ensureBuild() {
  if (current()) return ui.build;
  const out = await actions.createGuide(ui.player);
  ui.build = out.id;
  return ui.build;
}

async function upload(files) {
  if (!ui.player || ui.busy) return;
  const list = [...files].filter((f) => f && (f.type.startsWith("image/") || /\.(png|jpe?g|webp|gif)$/i.test(f.name)));
  if (!list.length) { ui.error = "Only pictures can go in a guide (PNG, JPG, WebP or GIF)."; draw(); return; }
  ui.busy = true; ui.error = ""; ui.note = ""; draw();
  const act = ui.act, notes = [];
  let added = 0;
  try {
    const bid = await ensureBuild();
    for (const f of list) {
      const have = buildById(bid)?.acts?.[act]?.length || 0;
      if (have >= perAct()) { notes.push(`Act ${act} is full: ${list.length - added} not added.`); break; }
      if (f.size > MAX_FILE) { notes.push(`${f.name || "Picture"}: bigger than 5 MB, not added.`); continue; }
      try { await actions.addGuidePicture(bid, act, f); added++; } catch (e) { notes.push(e.message); }
    }
  } catch (e) { notes.push(e.message); }
  ui.busy = false;
  ui.note = added ? `${added} picture${added > 1 ? "s" : ""} added to Act ${act}. Add a caption below.` : "";
  ui.error = notes.join(" ");
  draw();
}

async function importZip(file) {
  if (!file || !ui.player) return;
  ui.busy = true; ui.error = ""; ui.note = ""; draw();
  try {
    const out = await actions.importGuide(ui.player, file);
    ui.build = out.id;
    const b = current();
    ui.note = `Imported “${b?.name}” for ${ui.player}${guideFor(ui.player)?.id === out.id ? "" : ". Click Follow this build to show it in the viewer"}.`;
  } catch (e) { ui.error = e.message || "Couldn’t reach the hub."; }
  ui.busy = false;
  draw();
}

function saveActs(mutate) {
  const b = current();
  if (!b) return;
  const acts = actsCopy(b);
  mutate(acts[ui.act] ||= []);
  if (!acts[ui.act].length) delete acts[ui.act];
  return run(() => actions.updateGuide(b.id, { acts }));
}

let root = null, fileInput = null, zipInput = null;
const draw = () => { if (root?.dataset.view === "guideEdit") render(root, { name: ui.player }); };

function selectPlayer(name) {
  ui.player = name;
  Object.assign(ui, { armed: null, note: "", error: "", newOpen: false, nbName: "", nbFrom: "", nbGame: "" });
  ui.build = guideFor(name)?.id || null;
  const p = state.players[name], cur = p ? guideAct(p).act : null;
  const b = current();
  ui.act = cur || (b ? Number(Object.keys(b.acts)[0]) || 1 : 1);
  navigate(guideEditHref(name), { replace: true });
}

function hiddenInput(accept, multiple, onFiles) {
  const el = document.createElement("input");
  Object.assign(el, { type: "file", accept, multiple, hidden: true });
  document.body.appendChild(el);
  el.addEventListener("change", () => { const f = [...el.files]; el.value = ""; onFiles(f); });
  return el;
}

let wired = false;
function wire() {
  if (wired) return;
  wired = true;
  fileInput = hiddenInput("image/png,image/jpeg,image/webp,image/gif", true, upload);
  zipInput = hiddenInput(".zip,application/zip", false, (f) => importZip(f[0]));

  root.addEventListener("click", (e) => {
    if (root.dataset.view !== "guideEdit") return;
    const t = e.target;
    const arm = t.closest("[data-arm]")?.dataset.arm;
    if (ui.armed && arm !== ui.armed) { ui.armed = null; draw(); }
    const pl = t.closest("[data-player]");
    if (pl) { selectPlayer(pl.dataset.player); return; }
    const tab = t.closest("[data-tab]");
    if (tab) { ui.act = Number(tab.dataset.tab); ui.note = ""; ui.error = ""; draw(); return; }
    const a = t.closest("[data-action]")?.dataset.action;
    if (a === "upload") { fileInput.click(); return; }
    if (a === "import") { zipInput.click(); return; }
    if (a === "new-build") { ui.newOpen = !ui.newOpen; draw(); if (ui.newOpen) root.querySelector("#nb-name")?.focus(); return; }
    if (a === "cancel-new") { ui.newOpen = false; draw(); return; }
    if (a === "follow") { run(() => actions.followGuide(ui.player, ui.build)); return; }
    if (a === "delete-build") {
      if (ui.armed !== "build") { ui.armed = "build"; draw(); return; }
      ui.armed = null;
      const gone = ui.build;
      run(async () => { await actions.deleteGuide(gone); ui.build = guideFor(ui.player)?.id || null; ui.note = "Build deleted."; });
      return;
    }
    const mv = t.closest("[data-move]");
    if (mv) {
      const i = Number(mv.dataset.idx), j = i + Number(mv.dataset.move);
      saveActs((pics) => { if (pics[j]) [pics[i], pics[j]] = [pics[j], pics[i]]; });
      return;
    }
    const rm = t.closest("[data-remove]");
    if (rm) {
      if (ui.armed !== rm.dataset.arm) { ui.armed = rm.dataset.arm; draw(); return; }
      ui.armed = null;
      saveActs((pics) => pics.splice(Number(rm.dataset.remove), 1));
    }
  });
  // Captions and the build name: saved when you leave the field or press Enter.
  root.addEventListener("change", (e) => {
    if (root.dataset.view !== "guideEdit") return;
    const t = e.target;
    if (t.classList.contains("ge-caption")) {
      const i = Number(t.dataset.idx), v = t.value;
      saveActs((pics) => { if (pics[i]) pics[i].caption = v; });
    } else if (t.dataset.field === "name") {
      run(() => actions.updateGuide(ui.build, { name: t.value }));
    } else if (t.dataset.field === "pick") {
      ui.build = t.value; ui.note = ""; ui.error = ""; draw();
    } else if (t.id === "nb-game") {
      ui.nbGame = t.value; draw();
    } else if (t.id === "nb-from") {
      ui.nbFrom = t.value; draw();
    }
  });
  root.addEventListener("input", (e) => {
    if (e.target.id === "ge-new-name") ui.newName = e.target.value;
    if (e.target.id === "nb-name") ui.nbName = e.target.value;
  });
  root.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.target.classList?.contains("ge-caption") || e.target.dataset?.field === "name")) e.target.blur();
    if (e.key === "Escape" && ui.newOpen) { ui.newOpen = false; draw(); }
  });
  root.addEventListener("submit", (e) => {
    e.preventDefault();
    if (e.target.matches('[data-action="new"]')) {
      const n = ui.newName.trim();
      if (!n) return;
      ui.newName = "";
      selectPlayer(n);
    } else if (e.target.matches('[data-action="create"]')) {
      const from = ui.nbFrom || null;
      run(async () => {
        const out = await actions.createGuide(ui.player, ui.nbName.trim(), from, ui.nbGame || null);
        ui.build = out.id;
        Object.assign(ui, { newOpen: false, nbName: "", nbFrom: "", nbGame: "" });
        const b = current();
        ui.note = `Made “${b?.name}”${from ? " as a copy" : ""}${guideFor(ui.player)?.id === out.id ? "." : ". Click Follow this build to show it in the viewer."}`;
      });
    }
  });
  // Paste a screenshot anywhere on the page (not into a text field holding text).
  document.addEventListener("paste", (e) => {
    if (root.dataset.view !== "guideEdit" || !ui.player) return;
    const files = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith("image/"));
    if (!files.length) return;
    e.preventDefault();
    upload(files);
  });
  root.addEventListener("dragover", (e) => {
    if (root.dataset.view !== "guideEdit" || !ui.player || !e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    if (!ui.dropping) { ui.dropping = true; root.querySelector(".ge-drop")?.classList.add("is-drop"); }
  });
  root.addEventListener("dragleave", (e) => {
    if (ui.dropping && !root.contains(e.relatedTarget)) { ui.dropping = false; root.querySelector(".ge-drop")?.classList.remove("is-drop"); }
  });
  root.addEventListener("drop", (e) => {
    if (root.dataset.view !== "guideEdit" || !e.dataTransfer?.files?.length) return;
    e.preventDefault();
    ui.dropping = false;
    const files = [...e.dataTransfer.files];
    if (files.length === 1 && /\.zip$/i.test(files[0].name)) importZip(files[0]);
    else upload(files);
  });
}

export function render(r, route) {
  root = r;
  if (root.dataset.view !== "guideEdit") {
    root.dataset.view = "guideEdit";
    root.innerHTML = `
    <div class="ge-page">
      <header class="ge-head">
        <a data-link href="/" class="btn btn-ghost">${icon("arrow-left", 16)} Dashboard</a>
        <div><h1 class="display ge-title">Leveling guides</h1>
          <span class="muted small">Pictures for each act. The viewer (<a data-link href="/guide">/guide</a>) follows the act the character has reached.</span></div>
        <div class="grow"></div><sound-control></sound-control>
      </header>
      <div class="ge-body"><aside class="ge-side" data-slot="side"></aside><section class="ge-main" data-slot="main"></section></div>
    </div>`;
  }
  wire();
  if (route.name && route.name !== ui.player) { selectPlayer(route.name); return; }
  if (ui.player && !current()) ui.build = guideFor(ui.player)?.id || null;   // deleted from another screen
  // Keep what is being typed in a field if a redraw comes in the middle.
  const a = document.activeElement, typing = a?.tagName === "INPUT" && root.contains(a) ? { key: a.dataset.key, value: a.value } : null;
  patch(root.querySelector('[data-slot="side"]'), sidebar());
  patch(root.querySelector('[data-slot="main"]'), main());
  if (typing?.key) {
    const again = root.querySelector(`[data-key="${CSS.escape(typing.key)}"]`);
    if (again && again.value !== typing.value) again.value = typing.value;
  }
}
