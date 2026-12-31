// World map (/map): where everyone is, on the game's own maps (Path of Exile 2).
//
// It rotates through the acts with online players; a click on an act holds it, "Auto" goes
// on. The map, the player list and the banners are in world-map.js, shared with the TV.

import { state } from "../store.js";
import { esc } from "../format.js";
import { actList, actLabel, hasWorldMap } from "../model.js";
import { nextAct } from "../map-layout.js";
import { data, loadMaps, preload, mapSec, racers, showing, mapNote, notices, listen, drawNotice, strip, drawMap, MAP_SHELL } from "../world-map.js";
import { patch } from "../ui/dom.js";
import { icon } from "../ui/icons.js";

const ui = { act: null, since: 0, hold: null };
const active = () => root?.dataset.view === "map";

/** Pick the act on screen: the held one, else the rotation's. */
function chooseAct(players) {
  const show = showing(players), t = performance.now();
  let act = ui.act;
  if (ui.hold) act = ui.hold;
  else if (!show.acts.includes(act)) act = act ? nextAct(show.acts, act) : show.acts[0];
  else if (t - ui.since >= mapSec() * 1000) { act = nextAct(show.acts, act); ui.since = t; }
  if (act !== ui.act) { ui.act = act; ui.since = t; }
  preload(nextAct(show.acts, act));
  return show;
}

function tabs(players) {
  const count = (a) => players.filter((p) => p.online && !p.map?.end && p.map?.act === a).length;
  return `${actList().map((a) => {
    const n = count(a);
    return `<button type="button" class="mp-tab ${n ? "has-players" : ""}" data-act="${a}" data-key="act:${a}" aria-pressed="${a === ui.act}"
      aria-label="${esc(actLabel(a))}, ${n} player${n === 1 ? "" : "s"}">${a}${n ? `<span class="mp-count">${n}</span>` : ""}</button>`;
  }).join("")}
  <button type="button" class="mp-tab mp-auto" data-auto data-key="auto" aria-pressed="${!ui.hold}" title="Show the acts with players in turn">Auto</button>`;
}

let root = null, timer = null, watcher = null, listening = false;

async function load() {
  await loadMaps();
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
  <div class="mp-page mp-web">
    <header class="mp-top">
      <h1 class="mp-title" data-slot="title"></h1>
      <span class="mp-note" data-slot="note" role="status"></span>
      <div class="mp-news-slot" data-slot="notice" role="status"></div>
      <div class="mp-tabs" role="group" aria-label="Act on screen" data-slot="tabs"></div>
      <div class="mp-tools"><a data-link href="/" class="btn btn-ghost">${icon("arrow-left", 16)} Dashboard</a><sound-control></sound-control></div>
    </header>
    ${MAP_SHELL}
    <div class="mp-strip" data-slot="strip"></div>
    <div class="mp-off" data-slot="off"></div>
  </div>`;
  if (!root._mapClicks) { root._mapClicks = true; root.addEventListener("click", onClick); }
  watcher?.disconnect();
  watcher = new ResizeObserver(() => { if (active() && data.maps) draw(); });
  watcher.observe(root.querySelector(".mp-map"));
  Object.assign(ui, { act: null, hold: null });
  notices.clear();
  if (!listening) { listening = true; listen(() => active() && hasWorldMap()); }
  load();
  clearInterval(timer);
  timer = setInterval(() => {                  // rotation, banners, and the end of a death
    if (!active()) { clearInterval(timer); watcher.disconnect(); return; }
    draw();
  }, 500);
}

function draw() {
  const slot = (n) => root.querySelector(`[data-slot="${n}"]`);
  const other = state.settings && !hasWorldMap();
  root.querySelector(".mp-page").classList.toggle("is-off", !!other);
  patch(slot("off"), other ? `${icon("map", 40, "var(--muted)")}<p>The world map is for Path of Exile 2.</p>
    <p class="muted">This race is played in ${esc(state.game.name)}. Change it in the dashboard’s settings.</p>` : "");
  if (other || !state.settings) return;
  const players = racers(), show = chooseAct(players), news = notices.tick(performance.now());
  patch(slot("title"), esc(actLabel(ui.act)));
  patch(slot("note"), esc(news ? "" : mapNote(ui.act, ui.hold ? "" : show.why)));
  drawNotice(slot("notice"), news);
  patch(slot("tabs"), tabs(players));
  patch(slot("strip"), strip(players, ui.act));
  drawMap(root.querySelector(".mp-map"), ui.act, players);
}

export function render(r) {
  root = r;
  if (!active()) shell();
  draw();
}
