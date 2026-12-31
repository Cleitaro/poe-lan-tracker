// World map editor (/map/edit), on a hub started with --edit-maps.
//
// Pick an act, add its screenshot, then place the zones: the next missing one is always
// selected, so placing an act is one click per zone. A pin can be dragged, nudged with the
// arrow keys, removed, or its zone marked "not on the map". "Framing" picks the part
// the screens will show (always the shape the hub gives, the same for every act). Everything is saved on the hub right away, in static/maps/.

import { actions } from "../store.js";
import { esc } from "../format.js";
import { patch } from "../ui/dom.js";
import { icon } from "../ui/icons.js";

const GAME = "poe2";
const MAX_WIDTH = 2560;      // px: bigger screenshots are scaled down
const QUALITY = 0.86;
const DRAG_PX = 5;           // less than this is a click
const MIN_CROP = 0.2;        // same as worldmap.py

const ui = {
  data: null, act: 1, zone: null, mode: "zones", names: true,
  busy: false, error: "", note: "", replace: null, dropping: false,
};

const game = () => ui.data.games[GAME];
const actInfo = (a = ui.act) => game().acts.find((x) => x.act === a);
const EMPTY = { image: null, size: null, crop: null, pins: {}, off: [] };
const mapOf = (a = ui.act) => game().maps[a] || EMPTY;
const isDone = (z, m) => !!m.pins[z.id] || m.off.includes(z.id);
const needed = (a) => actInfo(a).zones.filter((z) => !z.optional);
const missing = (a = ui.act) => needed(a).filter((z) => !isDone(z, mapOf(a)));
const zoneById = (id) => actInfo().zones.find((z) => z.id === id);
const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
const pct = (v) => `${(v * 100).toFixed(3)}%`;

/** The next zone without a pin, after `id` in the list, then from the top. */
function nextMissing(id) {
  const todo = missing(), all = actInfo().zones, i = all.findIndex((z) => z.id === id);
  return (todo.find((z) => all.indexOf(z) > i) || todo[0])?.id || null;
}

// ------------------------------------------------------------------ html
function tabs() {
  return game().acts.map(({ act, label }) => {
    const total = needed(act).length, left = missing(act).length;
    return `<button type="button" role="tab" class="ge-tab ${mapOf(act).image ? "has-page" : ""}" data-tab="${act}" data-key="tab:${act}" aria-selected="${act === ui.act}">
      ${esc(label)}<span class="ge-count" title="Zones placed">${total - left}/${total}</span></button>`;
  }).join("");
}

function sidebar() {
  const m = mapOf();
  const row = (z) => {
    const on = z.id === ui.zone, pin = m.pins[z.id], off = m.off.includes(z.id);
    return `<li><button type="button" class="me-zone ${on ? "is-on" : ""} ${pin || off ? "is-done" : ""}" data-zone="${esc(z.id)}" data-key="z:${esc(z.id)}" ${on ? 'aria-current="true"' : ""} ${m.image ? "" : "disabled"}>
      <span class="me-dot ${pin ? "is-pin" : off ? "is-off" : ""}"></span>
      <span class="me-zone-name">${esc(z.name)}</span>
      <span class="muted small">${off ? "not on map" : z.town ? "town" : z.level ?? ""}</span></button></li>`;
  };
  const zones = actInfo().zones, extra = zones.filter((z) => z.optional);
  return `
  <h2 class="ge-side-title">${esc(actInfo().label)} zones</h2>
  <ul class="me-zones">${zones.filter((z) => !z.optional).map(row).join("")}</ul>
  ${extra.length ? `<h2 class="ge-side-title">Trials and side areas (optional)</h2><ul class="me-zones">${extra.map(row).join("")}</ul>` : ""}`;
}

function bar() {
  const m = mapOf(), z = zoneById(ui.zone), left = missing().length;
  const msg = ui.error ? `<p class="form-error" role="alert">${esc(ui.error)}</p>` : "";
  if (ui.replace) {
    return `${msg}<div class="me-bar is-ask"><span>Replace the ${esc(actInfo().label)} picture? The pins stay where they are.</span><span class="grow"></span>
      <button type="button" class="btn btn-primary" data-action="replace-yes" data-key="ry">Replace</button>
      <button type="button" class="btn" data-action="replace-no" data-key="rn">Cancel</button></div>`;
  }
  if (!m.image) return msg;
  let todo = "";
  if (ui.mode === "crop") {
    todo = `<span>Drag the frame to move it, its corner to resize it. The screens show what is inside.</span>`;
  } else if (z) {
    const pin = m.pins[z.id], off = m.off.includes(z.id);
    todo = `<span>${pin ? "Selected" : off ? "Not on the map" : "Click the map to place"}: <b>${esc(z.name)}</b></span>
      ${pin || off ? `<button type="button" class="btn" data-action="clear" data-key="clear">${pin ? "Remove pin" : "Place it after all"}</button>` : ""}
      ${off ? "" : `<button type="button" class="btn" data-action="off" data-key="off">Not on the map</button>`}`;
  } else {
    todo = `<span>${left ? "Pick a zone in the list." : `Every zone of ${esc(actInfo().label)} is done. Pick one to change it.`}</span>`;
  }
  return `${msg}
  <div class="me-bar">
    ${todo}
    ${ui.note ? `<span class="muted small" role="status">${esc(ui.note)}</span>` : ""}
    <span class="grow"></span>
    ${ui.mode === "crop"
      ? `<button type="button" class="btn" data-action="crop-auto" data-key="cauto">Automatic</button>
         <button type="button" class="btn btn-primary" data-action="mode" data-key="mode">Done</button>`
      : `<label class="me-check"><input type="checkbox" data-field="names" data-key="names" ${ui.names ? "checked" : ""}> Zone names</label>
         <button type="button" class="btn" data-action="mode" data-key="mode">${icon("expand", 16)} Framing</button>
         <button type="button" class="btn" data-action="pick-file" data-key="pick" ${ui.busy ? "disabled" : ""}>${icon("upload", 16)} ${ui.busy ? "Working…" : "Replace picture"}</button>`}
  </div>`;
}

function picture() {
  const m = mapOf();
  if (m.image) return `<img class="me-img" src="/static/maps/${GAME}/${esc(m.image)}?v=${esc(m.v)}" width="${m.size[0]}" height="${m.size[1]}" alt="Map of ${esc(actInfo().label)}" draggable="false">`;
  return `
  <div class="me-empty">${icon("map", 32)}
    <p><b>Add the ${esc(actInfo().label)} map</b></p>
    <p class="muted small">Paste a screenshot (Ctrl+V), drop it here, or choose a file. Keep only the map (no top or bottom bar), with nothing hovered on it. Best size: 3310 × 1534, the same for every act.</p>
    <button type="button" class="btn btn-primary" data-action="pick-file" data-key="pick" ${ui.busy ? "disabled" : ""}>${ui.busy ? "Working…" : "Choose a file…"}</button>
  </div>`;
}

const cropHeight = (w, size) => (w * size[0]) / ui.data.ratio / size[1];
const frameStyle = ([x, y, w], size) => `left:${pct(x)};top:${pct(y)};width:${pct(w)};height:${pct(cropHeight(w, size))}`;

function layer() {
  const m = mapOf();
  if (!m.image) return "";
  if (ui.mode === "crop") {
    return `<div class="me-frame" style="${frameStyle(m.crop, m.size)}"><span class="me-handle"></span></div>`;
  }
  return actInfo().zones.filter((z) => m.pins[z.id]).map((z) => {
    const [x, y] = m.pins[z.id];
    return `<button type="button" class="me-pin ${z.id === ui.zone ? "is-on" : ""}" style="left:${pct(x)};top:${pct(y)}" data-pin="${esc(z.id)}" data-key="p:${esc(z.id)}" aria-label="${esc(z.name)}">
      <span class="me-pin-name ${ui.names || z.id === ui.zone ? "" : "is-hidden"} ${x > 0.85 ? "is-left" : ""}">${esc(z.name)}</span></button>`;
  }).join("");
}

// ------------------------------------------------------------------ changes
let saving = 0, queue = Promise.resolve();

/** Save in order. The hub's answer is only used once nothing newer is waiting. */
function save(act, body) {
  ui.error = ""; ui.note = "";
  saving++;
  queue = queue.then(async () => {
    let out = null, error = "";
    try { out = await actions.updateMap(GAME, act, body); }
    catch (e) { error = e.message || "Couldn’t reach the hub."; }
    saving--;
    if (error) {                          // show what the hub really has
      ui.error = `Not saved: ${error}`;
      try { out = await actions.getMaps(); } catch { /* hub down: keep what is on screen */ }
    }
    if (out && !saving) ui.data = out;
    draw();
  });
}

/** Change a pin on screen at once, then save it. v: [x, y], "off" or null. */
function setPin(id, v) {
  const m = mapOf(), pins = { ...m.pins }, off = m.off.filter((z) => z !== id);
  delete pins[id];
  if (v === "off") off.push(id); else if (v) pins[id] = v;
  game().maps[ui.act] = { ...m, pins, off };
  save(ui.act, { pins: { [id]: v } });
}

function setCrop(crop) {
  game().maps[ui.act] = { ...mapOf(), crop: crop || mapOf().crop };
  save(ui.act, { crop });
}

/** Any picture the browser can read → a JPEG of a reasonable size. */
async function toJpeg(file) {
  let bmp;
  try { bmp = await createImageBitmap(file); } catch { throw new Error("That file isn’t a picture this browser can read."); }
  const k = Math.min(1, MAX_WIDTH / bmp.width);
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * k);
  c.height = Math.round(bmp.height * k);
  const ctx = c.getContext("2d");
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(bmp, 0, 0, c.width, c.height);
  bmp.close();
  return new Promise((ok, no) => c.toBlob((b) => (b ? ok(b) : no(new Error("Couldn’t convert that picture."))), "image/jpeg", QUALITY));
}

function offerImage(file) {
  if (!file || ui.busy || !ui.data?.edit) return;
  ui.error = ""; ui.note = "";
  if (mapOf().image) { ui.replace = { file, act: ui.act }; draw(); } else putImage(file, ui.act);
}

async function putImage(file, act) {
  ui.busy = true; ui.replace = null; draw();
  try {
    const jpg = await toJpeg(file);
    await queue;                          // pins still being saved go first
    ui.data = await actions.setMapImage(GAME, act, jpg);
    ui.note = `${actInfo(act).label} picture saved (${Math.round(jpg.size / 1024)} KB).`;
    if (act === ui.act && !ui.zone) ui.zone = nextMissing(null);
  } catch (e) { ui.error = e.message || "Couldn’t reach the hub."; }
  ui.busy = false;
  draw();
}

function openAct(act) {
  Object.assign(ui, { act, mode: "zones", replace: null, error: "", note: "" });
  ui.zone = mapOf().image ? nextMissing(null) : null;
}

// ------------------------------------------------------------------ pointer
function startDrag(e) {
  const lay = e.target.closest(".me-layer");
  if (!lay || e.button !== 0 || !mapOf().image || ui.replace) return;
  e.preventDefault();
  const box = lay.getBoundingClientRect();
  const at = (ev) => [clamp((ev.clientX - box.left) / box.width, 0, 1), clamp((ev.clientY - box.top) / box.height, 0, 1)];
  const act = ui.act, from = at(e), pin = e.target.closest("[data-pin]"), frame = lay.querySelector(".me-frame");
  const { size, crop, pins } = mapOf();
  let moved = false, result = null;

  const move = (ev) => {
    if (!moved && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) < DRAG_PX) return;
    moved = true;
    const [px, py] = at(ev), dx = px - from[0], dy = py - from[1];
    if (ui.mode === "crop") {
      if (!frame?.contains(e.target)) return;
      let [x, y, w] = crop;
      if (e.target.closest(".me-handle")) {
        const widest = Math.min(1 - x, (1 - y) / cropHeight(1, size));
        w = clamp(w + dx, Math.min(MIN_CROP, widest), widest);
      } else {
        x = clamp(x + dx, 0, 1 - w);
        y = clamp(y + dy, 0, Math.max(0, 1 - cropHeight(w, size)));
      }
      result = [x, y, w];
      frame.style.cssText = frameStyle(result, size);
    } else if (pin) {
      const [x, y] = pins[pin.dataset.pin];
      result = [clamp(x + dx, 0, 1), clamp(y + dy, 0, 1)];
      pin.style.left = pct(result[0]);
      pin.style.top = pct(result[1]);
    }
  };
  const stop = (ev) => {
    removeEventListener("pointermove", move);
    removeEventListener("pointerup", stop);
    removeEventListener("pointercancel", stop);
    lay._html = null;                     // styles were changed by hand: redraw for sure
    if (ev.type === "pointerup" && act === ui.act) {
      if (ui.mode === "crop") { if (result) setCrop(result); }
      else if (pin) { ui.zone = pin.dataset.pin; if (result) setPin(ui.zone, result); }
      else if (!moved && ui.zone) {
        const id = ui.zone, again = !!mapOf().pins[id];
        setPin(id, from);
        if (!again) ui.zone = nextMissing(id);
      }
    }
    draw();
  };
  addEventListener("pointermove", move);
  addEventListener("pointerup", stop);
  addEventListener("pointercancel", stop);
}

let nudge = null;   // {id, act, pos, timer}: arrow keys, saved once they stop
function flushNudge() {
  if (!nudge) return;
  clearTimeout(nudge.timer);
  const { id, act, pos } = nudge;
  nudge = null;
  save(act, { pins: { [id]: pos } });
}

function onKey(e) {
  if (root?.dataset.view !== "mapEdit" || !ui.data?.edit || /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName)) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "Escape") {
    if (ui.replace) ui.replace = null; else if (ui.mode === "crop") ui.mode = "zones"; else ui.zone = null;
    draw();
    return;
  }
  const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
  const m = mapOf();
  if (!d || !ui.zone || !m.image || ui.mode !== "zones" || ui.replace) return;
  e.preventDefault();
  const step = e.shiftKey ? 10 : 1, [x, y] = m.pins[ui.zone] || [0.5, 0.5];
  const pos = [clamp(x + (d[0] * step) / m.size[0], 0, 1), clamp(y + (d[1] * step) / m.size[1], 0, 1)];
  if (nudge && (nudge.id !== ui.zone || nudge.act !== ui.act)) flushNudge();
  clearTimeout(nudge?.timer);
  game().maps[ui.act] = { ...m, pins: { ...m.pins, [ui.zone]: pos }, off: m.off.filter((z) => z !== ui.zone) };
  nudge = { id: ui.zone, act: ui.act, pos, timer: setTimeout(flushNudge, 400) };
  draw();
}

// ------------------------------------------------------------------ page
let root = null, fileInput = null, wired = false;
const active = () => root?.dataset.view === "mapEdit";
const draw = () => { if (active()) render(root); };

function wire() {
  if (wired) return;
  wired = true;
  fileInput = document.createElement("input");
  Object.assign(fileInput, { type: "file", accept: "image/*", hidden: true, id: "map-file" });
  document.body.appendChild(fileInput);
  fileInput.addEventListener("change", () => { const f = fileInput.files[0]; fileInput.value = ""; offerImage(f); });

  root.addEventListener("pointerdown", (e) => { if (active()) { flushNudge(); startDrag(e); } });
  root.addEventListener("click", (e) => {
    if (!active() || !ui.data) return;
    const t = e.target;
    flushNudge();
    const tab = t.closest("[data-tab]");
    if (tab) { openAct(Number(tab.dataset.tab)); draw(); return; }
    const z = t.closest("[data-zone]")?.dataset.zone || t.closest("[data-pin]")?.dataset.pin;
    if (z) { ui.zone = z; ui.mode = "zones"; draw(); return; }
    switch (t.closest("[data-action]")?.dataset.action) {
      case "pick-file": fileInput.click(); break;
      case "replace-yes": putImage(ui.replace.file, ui.replace.act); break;
      case "replace-no": ui.replace = null; draw(); break;
      case "mode": ui.mode = ui.mode === "crop" ? "zones" : "crop"; draw(); break;
      case "crop-auto": setCrop(null); break;
      case "clear": setPin(ui.zone, null); draw(); break;
      case "off": { const id = ui.zone; setPin(id, "off"); ui.zone = nextMissing(id); draw(); break; }
      default:
    }
  });
  root.addEventListener("change", (e) => {
    if (active() && e.target.dataset?.field === "names") { ui.names = e.target.checked; draw(); }
  });
  document.addEventListener("keydown", onKey);
  document.addEventListener("paste", (e) => {
    const f = active() && [...(e.clipboardData?.files || [])].find((x) => x.type.startsWith("image/"));
    if (f) { e.preventDefault(); offerImage(f); }
  });
  const drop = (on) => { ui.dropping = on; root.querySelector(".me-stage")?.classList.toggle("is-drop", on); };
  root.addEventListener("dragover", (e) => {
    if (!active() || !e.dataTransfer?.types?.includes("Files")) return;
    e.preventDefault();
    if (!ui.dropping) drop(true);
  });
  root.addEventListener("dragleave", (e) => { if (ui.dropping && !root.contains(e.relatedTarget)) drop(false); });
  root.addEventListener("drop", (e) => {
    if (!active() || !e.dataTransfer?.files?.length) return;
    e.preventDefault();
    drop(false);
    offerImage(e.dataTransfer.files[0]);
  });
}

async function load() {
  try {
    ui.data = await actions.getMaps();
    openAct(ui.act);
  } catch (e) { ui.error = e.message || "Couldn’t reach the hub."; }
  draw();
}

export function render(r) {
  root = r;
  if (root.dataset.view !== "mapEdit") {
    root.dataset.view = "mapEdit";
    root.innerHTML = `
    <div class="ge-page me-page">
      <header class="ge-head">
        <a data-link href="/" class="btn btn-ghost">${icon("arrow-left", 16)} Dashboard</a>
        <div><h1 class="display ge-title">Map editor</h1>
          <span class="muted small">Where each Path of Exile 2 zone is on the world map. Saved in <code>static/maps/</code>.</span></div>
        <div class="grow"></div><sound-control></sound-control>
      </header>
      <div data-slot="off"></div>
      <div class="me-body" hidden>
        <div class="ge-tabs" role="tablist" aria-label="Acts" data-slot="tabs"></div>
        <div class="me-cols">
          <aside class="me-side" data-slot="side"></aside>
          <section class="me-main">
            <div class="me-bar-slot" data-slot="bar"></div>
            <div class="me-stage"><div data-slot="img"></div><div class="me-layer" data-slot="layer"></div></div>
          </section>
        </div>
      </div>
    </div>`;
    wire();
    ui.data = null; ui.error = "";
    load();
  }
  const slot = (n) => root.querySelector(`[data-slot="${n}"]`);
  const ready = !!ui.data?.edit;
  root.querySelector(".me-body").hidden = !ready;
  patch(slot("off"), ready ? "" : !ui.data ? (ui.error ? `<p class="form-error" role="alert">${esc(ui.error)}</p>` : "")
    : `<div class="ge-hint">${icon("map", 28)}<p>The map editor is off.</p>
       <p class="muted small">It changes the tracker’s own files, so it needs a hub started for it: <code>python hub.py --edit-maps</code></p></div>`);
  if (!ready) return;
  patch(slot("tabs"), tabs());
  patch(slot("side"), sidebar());
  patch(slot("bar"), bar());
  patch(slot("img"), picture());
  patch(slot("layer"), layer());
  const stage = root.querySelector(".me-stage");
  stage.classList.toggle("has-image", !!mapOf().image);
  stage.classList.toggle("is-placing", ui.mode === "zones" && !!ui.zone);
}
