// World map (/map): where everyone is, on the game's own maps (Path of Exile 2).
//
// It rotates through the acts with online players; a click on an act holds it, "Auto" goes
// on. The hub decides where a player is (player.map, see worldmap.py): on a pin, dimmed at
// their last place when they are somewhere that isn't on the map, or beyond the campaign.

import { state, playerList, actions, now } from "../store.js";
import { esc } from "../format.js";
import { sigilSvg } from "../sigils.js";
import { phaseOf, placeOf, actList, actLabel, otherGame } from "../model.js";
import { actsToShow, nextAct, groupNear, placeLabels, toFrame } from "../map-layout.js";
import { patch } from "../ui/dom.js";
import { icon } from "../ui/icons.js";

const GAME = "poe2";
const DEATH_SEC = 6;          // how long a death shows on the map
const NEAR = 0.024;           // closer than this (part of the map's width) = same waypoint
const RING = 45, ICON = 28;   // px at 1920 wide: a player's ring, the game's own icons

const ui = { maps: null, ratio: 1, error: "", loading: false, act: null, since: 0, hold: null };

const active = () => root?.dataset.view === "map";
const mapOf = (act) => ui.maps?.[act]?.image ? ui.maps[act] : null;
const src = (m) => `/static/maps/${GAME}/${m.image}?v=${m.v}`;

// ------------------------------------------------------------------ what to show
const racers = () => playerList().filter((p) => !otherGame(p));

/** Pick the act on screen: the held one, else the rotation's. */
function chooseAct(players) {
  const show = actsToShow(players, actList().at(-1));
  const sec = state.settings?.map?.sec || 20, t = performance.now();
  let act = ui.act;
  if (ui.hold) act = ui.hold;
  else if (!show.acts.includes(act)) act = act ? nextAct(show.acts, act) : show.acts[0];
  else if (t - ui.since >= sec * 1000) { act = nextAct(show.acts, act); ui.since = t; }
  if (act !== ui.act) { ui.act = act; ui.since = t; }
  const next = mapOf(nextAct(show.acts, act));
  if (next) new Image().src = src(next);       // ready before its turn
  return show;
}

/** Players who died in the last seconds: name -> zone. */
function deaths() {
  const out = {};
  for (const e of state.events.slice(-40)) {
    if (e.kind !== "death" || now() - e.ts > DEATH_SEC) continue;
    for (const n of e.players?.length ? e.players : [e.player]) out[n] = e.zone || "";
  }
  return out;
}

// ------------------------------------------------------------------ html
function tabs(players) {
  const count = (a) => players.filter((p) => p.online && !p.map?.end && p.map?.act === a).length;
  return `${actList().map((a) => {
    const n = count(a);
    return `<button type="button" class="mp-tab ${n ? "has-players" : ""}" data-act="${a}" data-key="act:${a}" aria-pressed="${a === ui.act}"
      aria-label="${esc(actLabel(a))}, ${n} player${n === 1 ? "" : "s"}">${a}${n ? `<span class="mp-count">${n}</span>` : ""}</button>`;
  }).join("")}
  <button type="button" class="mp-tab mp-auto" data-auto data-key="auto" aria-pressed="${!ui.hold}" title="Show the acts with players in turn">Auto</button>`;
}

const NOTES = { live: "", endgame: "Everyone is beyond the campaign", offline: "Nobody is online", empty: "Waiting for players" };

function markerHtml(it, i, n) {
  return `${it.dim ? "" : `<div class="mp-wave"></div>`}<div class="mp-glow"></div>
    <div class="mp-ring" style="background:conic-gradient(from ${i / n}turn, var(--c) ${1 / n}turn, #0000 0)"></div>
    ${it.dead != null ? `<div class="mp-skull">${icon("skull", 24, "currentColor", 2)}</div>` : ""}`;
}

function nameHtml({ p, dead }) {
  const lvl = p.state?.character ? p.state.level : "";
  return `<b style="--c:${dead != null ? "var(--danger)" : p.color}">${dead != null ? icon("skull", 18) : sigilSvg(p, 18)}<span>${esc(p.name)}</span></b>${lvl ? `<i>${lvl}</i>` : ""}`;
}

const placeText = ({ p, dead }) => (dead != null ? `Died${dead ? ` in ${dead}` : ""}` : p.online ? placeOf(p) : "offline");

/** Names (partied players linked), then the place: once if it's the same for all. */
function labelHtml(items) {
  const same = items.every((it) => placeText(it) === placeText(items[0]));
  if (!same) return items.map((it) => `<div class="mp-names">${nameHtml(it)}<small>${esc(placeText(it))}</small></div>`).join("");
  const done = new Set(), parts = [];
  for (const it of items) {
    if (done.has(it.p.name)) continue;
    const party = items.filter((o) => o === it || (!done.has(o.p.name) && it.p.together?.includes(o.p.name)));
    party.forEach((o) => done.add(o.p.name));
    parts.push(`<span class="mp-party">${party.map(nameHtml).join(`<span class="mp-link">${icon("link", 18, "var(--gold)")}<span class="visually-hidden">with</span></span>`)}</span>`);
  }
  return `<div class="mp-names">${parts.join("")}</div><small>${esc(placeText(items[0]))}</small>`;
}

function chip(p) {
  const end = p.map?.end, act = p.map?.act;
  const place = !p.online ? "offline" : end ? [phaseOf(p).label, placeOf(p)].filter((x) => x && x !== "—").join(" · ")
    : `${act && act !== ui.act ? `${actLabel(act)} · ` : ""}${placeOf(p)}`;
  const inner = `${sigilSvg(p, 20)}<b>${esc(p.name)}</b><span class="mp-place">${esc(place)}</span>`;
  const cls = `mp-chip ${p.online ? "" : "is-off"} ${!end && act === ui.act ? "is-here" : ""}`;
  return act && !end
    ? `<button type="button" class="${cls}" style="--c:${p.color}" data-act="${act}" data-key="chip:${esc(p.name)}" title="Show ${esc(actLabel(act))}">${inner}</button>`
    : `<div class="${cls}" style="--c:${p.color}">${inner}</div>`;
}

function strip(players) {
  const beyond = players.filter((p) => p.map?.end), rest = players.filter((p) => !p.map?.end);
  return `${rest.map(chip).join("")}${beyond.length
    ? `<div class="mp-beyond"><span class="mp-beyond-title">Beyond the campaign</span>${beyond.map(chip).join("")}</div>` : ""}`;
}

// ------------------------------------------------------------------ the map
/** Keep one element per item, so markers glide and nothing blinks when it didn't change. */
function sync(box, items) {
  const old = new Map([...box.children].map((el) => [el.dataset.k, el]));
  return items.map((it) => {
    let el = old.get(it.key);
    old.delete(it.key);
    if (!el) {
      el = document.createElement("div");
      el.dataset.k = it.key;
      box.appendChild(el);
    }
    el.className = it.cls;
    for (const [k, v] of Object.entries(it.style || {})) el.style.setProperty(k, v);
    patch(el, it.html);
    return el;
  }).concat([...old.values()].map((el) => { el.remove(); return null; })).filter(Boolean);
}

function drawPicture(m) {
  const box = root.querySelector(".mp-pic"), url = m ? src(m) : "";
  if (box.dataset.src === url) return;
  box.dataset.src = url;
  const old = [...box.children];
  if (m) {
    const [cx, cy, cw] = m.crop, h = (m.size[1] / m.size[0]) * ui.ratio / cw;   // picture height, in map heights
    const img = document.createElement("img");
    img.alt = `Map of ${actLabel(ui.act)}`;
    img.style.cssText = `width:${100 / cw}%;left:${(-100 * cx) / cw}%;top:${-100 * cy * h}%`;
    img.src = url;
    box.appendChild(img);
  }
  setTimeout(() => old.forEach((el) => el.remove()), old.length && m ? 900 : 0);   // the new one fades in over it
}

function drawPlayers(players, m) {
  const box = root.querySelector(".mp-map"), w = box.clientWidth, h = box.clientHeight, k = Math.max(w / 1920, 0.42);
  const died = deaths();
  const at = (pin) => { const [x, y] = toFrame(pin, m.crop, m.size, ui.ratio); return [x * w, y * h]; };
  const items = !m ? [] : players.filter((p) => p.map && !p.map.end && p.map.act === ui.act && m.pins[p.map.zone]).map((p) => {
    const [x, y] = at(m.pins[p.map.zone]), dead = p.name in died ? died[p.name] : null;
    return { p, x, y, dead, dim: dead == null && !(p.online && p.map.here) };
  });
  const groups = groupNear(items, NEAR * w);
  sync(root.querySelector(".mp-marks"), groups.flatMap((g) => g.items.map((it, i) => ({
    key: `${ui.act}:${it.p.name}`, html: markerHtml(it, i, g.items.length),
    cls: `mp-mark ${it.dim ? "is-dim" : ""} ${it.dead != null ? "is-dead" : ""}`,
    style: { left: `${(100 * g.x) / w}%`, top: `${(100 * g.y) / h}%`, "--c": it.dead != null ? "var(--danger)" : it.p.color, "--share": 1 / Math.sqrt(g.items.length) },
  }))));
  const labels = sync(root.querySelector(".mp-labels"), groups.map((g) => ({
    key: `${ui.act}:${g.items.map((it) => it.p.name).join("+")}`, html: labelHtml(g.items),
    cls: `mp-label ${g.items.every((it) => it.dim) ? "is-dim" : ""}`,
  })));
  const taken = new Set(items.map((it) => it.p.map.zone));
  const icons = m ? Object.entries(m.pins).filter(([z]) => !taken.has(z)).map(([, pin]) => at(pin)) : [];
  const spots = placeLabels(groups.map((g, i) => ({ x: g.x, y: g.y, w: labels[i].offsetWidth, h: labels[i].offsetHeight })), RING * k, { w, h }, icons, ICON * k);
  spots.forEach((s, i) => { labels[i].style.left = `${s.x}px`; labels[i].style.top = `${s.y}px`; });
}

// ------------------------------------------------------------------ page
let root = null, timer = null, watcher = null;

async function load() {
  if (ui.loading) return;
  ui.loading = true;
  try {
    const out = await actions.getMaps();
    ui.maps = out.games[GAME].maps; ui.ratio = out.ratio; ui.error = "";
  } catch (e) { ui.error = e.message || "Couldn’t reach the hub."; }
  ui.loading = false;
  if (active()) draw();
}

function onClick(e) {
  if (!active()) return;
  const act = e.target.closest("[data-act]");
  if (act) ui.hold = Number(act.dataset.act);
  else if (e.target.closest("[data-auto]")) { ui.hold = null; ui.since = performance.now(); }
  else return;
  draw();
}

function shell() {
  root.dataset.view = "map";
  root.innerHTML = `
  <div class="mp-page">
    <header class="mp-top">
      <h1 class="mp-title" data-slot="title"></h1>
      <span class="mp-note" data-slot="note" role="status"></span>
      <div class="mp-tabs" role="group" aria-label="Act on screen" data-slot="tabs"></div>
      <div class="mp-tools"><a data-link href="/" class="btn btn-ghost">${icon("arrow-left", 16)} Dashboard</a><sound-control></sound-control></div>
    </header>
    <div class="mp-map"><div class="mp-pic"></div><div class="mp-marks"></div><div class="mp-labels"></div></div>
    <div class="mp-strip" data-slot="strip"></div>
    <div class="mp-off" data-slot="off"></div>
  </div>`;
  if (!root._mapClicks) { root._mapClicks = true; root.addEventListener("click", onClick); }
  watcher?.disconnect();
  watcher = new ResizeObserver(() => { if (active() && ui.maps) draw(); });
  watcher.observe(root.querySelector(".mp-map"));
  Object.assign(ui, { act: null, hold: null });
  load();
  clearInterval(timer);
  timer = setInterval(() => {                  // rotation, and the end of a death
    if (!active()) { clearInterval(timer); watcher.disconnect(); return; }
    if (!ui.maps && ui.error) load(); else draw();
  }, 1000);
}

function draw() {
  const slot = (n) => root.querySelector(`[data-slot="${n}"]`);
  const other = state.settings && state.game.id !== GAME;
  root.querySelector(".mp-page").classList.toggle("is-off", !!other);
  patch(slot("off"), other ? `${icon("map", 40, "var(--muted)")}<p>The world map is for Path of Exile 2.</p>
    <p class="muted">This race is played in ${esc(state.game.name)}. Change it in the dashboard’s settings.</p>` : "");
  if (other || !state.settings) return;
  const players = racers(), show = chooseAct(players), m = mapOf(ui.act);
  patch(slot("title"), esc(actLabel(ui.act)));
  patch(slot("note"), esc(ui.error || (!ui.maps ? "Loading…" : !m ? "This act has no map yet" : ui.hold ? "" : NOTES[show.why])));
  patch(slot("tabs"), tabs(players));
  patch(slot("strip"), strip(players));
  if (!ui.maps) return;
  drawPicture(m);
  drawPlayers(players, m);
}

export function render(r) {
  root = r;
  if (!active()) shell();
  draw();
}
