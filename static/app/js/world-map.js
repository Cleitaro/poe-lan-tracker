// The world map itself, shared by the /map page and the TV's Map scene: the act's picture,
// the players on it, the list of players under it and the banners.
//
// The hub decides where a player is (player.map, see worldmap.py): on a pin, dimmed at
// their last place when they are somewhere that isn't on the map, or beyond the campaign.

import { state, playerList, actions, now, onEvent } from "./store.js";
import { esc, dur, ordinal } from "./format.js";
import { sigilSvg } from "./sigils.js";
import { phaseOf, placeOf, actList, actLabel, otherGame, clockMode } from "./model.js";
import { actsToShow, groupNear, placeLabels, toFrame } from "./map-layout.js";
import { Notices } from "./notices.js";
import { patch } from "./ui/dom.js";
import { icon } from "./ui/icons.js";

const GAME = "poe2";
const DEATH_SEC = 6;          // how long a death shows on the map
const NEAR = 0.024;           // closer than this (part of the map's width) = same waypoint
const RING = 45, ICON = 28;   // px at 1920 wide: a player's ring, the game's own icons

// ------------------------------------------------------------------ pictures and pins
/** From the hub (loadMaps): maps = act -> {image, size, crop, pins}. */
export const data = { maps: null, ratio: 1, error: "", loading: false };

export async function loadMaps() {
  if (data.loading) return;
  data.loading = true;
  try {
    const out = await actions.getMaps();
    data.maps = out.games[GAME].maps; data.ratio = out.ratio; data.error = "";
  } catch (e) {
    data.error = e.message || "Couldn’t reach the hub.";
    setTimeout(loadMaps, 5000);                // the views redraw by themselves
  }
  data.loading = false;
}

const mapOf = (act) => (data.maps?.[act]?.image ? data.maps[act] : null);
const src = (m) => `/static/maps/${GAME}/${m.image}?v=${m.v}`;

const loaded = new Set();
/** Load an act's picture before its turn. */
export function preload(act) {
  const m = mapOf(act), url = m && src(m);
  if (!m || loaded.has(url)) return;
  loaded.add(url);
  new Image().src = url;
}

// ------------------------------------------------------------------ what to show
export const mapSec = () => state.settings?.map?.sec || 20;
export const racers = () => playerList().filter((p) => !otherGame(p));
export const showing = (players) => actsToShow(players, actList().at(-1));
const NOTES = { live: "", endgame: "Everyone is beyond the campaign", offline: "Nobody is online", empty: "Waiting for players" };
/** Why this act is on screen, when it isn't simply its turn, or what is missing. */
export const mapNote = (act, why) => data.error || (!data.maps ? "Loading…" : !mapOf(act) ? "This act has no map yet" : NOTES[why] || "");

/** Players who died in the last seconds: name -> zone. */
function deaths() {
  const out = {};
  for (const e of state.events.slice(-40)) {
    if (e.kind !== "death" || now() - e.ts > DEATH_SEC) continue;
    for (const n of e.players?.length ? e.players : [e.player]) out[n] = e.zone || "";
  }
  const n = notices.current;                   // its banner may come later
  if (n?.kind === "death") for (const p of n.players) out[p] = n.zone || "";
  return out;
}

// ------------------------------------------------------------------ banners
export const notices = new Notices();
export const bannersOn = () => state.settings?.map?.notices !== false;

/** Queue the banners of the events that arrive while `when()` says the map is on screen. */
export function listen(when) {
  onEvent((ev, changed) => {
    if (!when()) return;
    if (changed) notices.update(ev);
    else if (ev.notice) notices.add(ev, performance.now());
  });
}

const LOOK = {
  death: ["skull", "var(--danger)"], boss: ["swords", "var(--boss)"], level: ["up", "var(--gold-bright)"],
  act: ["flag", "var(--gold)"], record: ["clock", "var(--gold)"],
};

/** Second line of a banner. */
function detail(ev, p) {
  const st = p?.state || {}, bits = [];
  if (ev.kind === "death") {
    if (ev.act >= 1 && actList().includes(ev.act)) bits.push(actLabel(ev.act));
    if (st.level) bits.push(`level ${st.level}`);
    if (st.deaths) bits.push(`${ordinal(st.deaths)} death`);
  } else if (ev.kind === "boss") {
    if (ev.attempt) bits.push(`attempt ${ev.attempt}`);
  } else if (ev.kind === "level") {
    if (st.class) bits.push(st.class);
  } else {
    const start = state.race.effective_start;
    const t = ev.t ?? (clockMode() === "personal" ? ev.t_active : start && ev.ts > start ? ev.ts - start : null);
    if (ev.place) bits.push(`${ordinal(ev.place)} place`);
    else if (ev.first) bits.push("first to finish it");
    if (t != null) bits.push(dur(t));
    if (ev.record && ev.prev_t > ev.t) bits.push(`${dur(ev.prev_t - ev.t)} faster than ${ev.prev}`);
  }
  const text = bits.join(" · ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function headline(ev) {
  if (ev.kind === "death") return ev.boss ? `died fighting ${ev.boss}` : `died in ${ev.zone || "an unknown place"}`;
  if (ev.kind === "level") return `reached level ${ev.level}`;
  if (ev.record) return `set a new record on ${ev.done_label}`;
  if (ev.kind === "act" && ev.done_label && !ev.place) return `finished ${ev.done_label}${ev.players.length > 1 ? " together" : ""}`;
  return ev.text;
}

export function noticeHtml(ev) {
  if (!ev) return "";
  const [name, color] = LOOK[ev.record ? "record" : ev.kind] || LOOK.act;
  const who = ev.players.map((n) => `<b style="color:${state.players[n]?.color || ev.color}">${esc(n)}</b>`).join(" <em>&amp;</em> ");
  const more = detail(ev, state.players[ev.players[0]]);
  return `<div class="mp-notice" style="--e:${color}"><span class="mp-notice-icon">${icon(name, 32)}</span>
    <span class="mp-notice-text"><span class="mp-notice-line">${who} ${esc(headline(ev))}</span>${more ? `<small>${esc(more)}</small>` : ""}</span></div>`;
}

/** Put the banner in its slot. Only a new event slides in; a partner joining only changes
 *  the text. The level and the number of deaths stay as they were when it appeared. */
export function drawNotice(slot, ev) {
  if (slot._ev === ev) return;
  slot._ev = ev;
  const isNew = String(ev?.id ?? "") !== (slot.dataset.ev || "");
  if (isNew) slot.dataset.ev = ev?.id ?? "";
  if (patch(slot, noticeHtml(ev)) && ev && isNew) slot.firstElementChild.classList.add("is-new");
}

// ------------------------------------------------------------------ html
function markerHtml(it, i, n) {
  return `${it.dim ? "" : `<div class="mp-wave"></div>`}<div class="mp-glow"></div><div class="mp-news"></div>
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

function chip(p, shown, buttons) {
  const end = p.map?.end, act = p.map?.act;
  const place = !p.online ? "offline" : end ? [phaseOf(p).label, placeOf(p)].filter((x) => x && x !== "—").join(" · ")
    : `${act && act !== shown ? `${actLabel(act)} · ` : ""}${placeOf(p)}`;
  const inner = `${sigilSvg(p, 20)}<b>${esc(p.name)}</b><span class="mp-place">${esc(place)}</span>`;
  const cls = `mp-chip ${p.online ? "" : "is-off"} ${!end && act === shown ? "is-here" : ""}`;
  return buttons && act && !end
    ? `<button type="button" class="${cls}" style="--c:${p.color}" data-act="${act}" data-key="chip:${esc(p.name)}" title="Show ${esc(actLabel(act))}">${inner}</button>`
    : `<div class="${cls}" style="--c:${p.color}">${inner}</div>`;
}

/** Everyone in one line: who is where, then who is beyond the campaign. buttons: a click shows their act. */
export function strip(players, act, buttons = true) {
  const draw = (p) => chip(p, act, buttons);
  const beyond = players.filter((p) => p.map?.end), rest = players.filter((p) => !p.map?.end);
  return `${rest.map(draw).join("")}${beyond.length
    ? `<div class="mp-beyond"><span class="mp-beyond-title">Beyond the campaign</span>${beyond.map(draw).join("")}</div>` : ""}`;
}

// ------------------------------------------------------------------ the map
export const MAP_SHELL = `<div class="mp-map"><div class="mp-pic"></div><div class="mp-marks"></div><div class="mp-labels"></div></div>`;

/** Draw an act and its players into a .mp-map element. */
export function drawMap(box, act, players) {
  if (!data.maps) return;
  const m = mapOf(act);
  drawPicture(box, m, act);
  drawPlayers(box, m, act, players);
}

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

function drawPicture(map, m, act) {
  const box = map.querySelector(".mp-pic"), url = m ? src(m) : "";
  if (box.dataset.src === url) return;
  box.dataset.src = url;
  const old = [...box.children];
  if (m) {
    const [cx, cy, cw] = m.crop, h = (m.size[1] / m.size[0]) * data.ratio / cw;   // picture height, in map heights
    const img = document.createElement("img");
    img.alt = `Map of ${actLabel(act)}`;
    img.style.cssText = `width:${100 / cw}%;left:${(-100 * cx) / cw}%;top:${-100 * cy * h}%`;
    img.src = url;
    box.appendChild(img);
  }
  setTimeout(() => old.forEach((el) => el.remove()), old.length && m ? 900 : 0);   // the new one fades in over it
}

function drawPlayers(box, m, act, players) {
  const w = box.clientWidth, h = box.clientHeight, k = Math.max(w / 1920, 0.42);
  const died = deaths(), news = notices.current?.players || [];
  const at = (pin) => { const [x, y] = toFrame(pin, m.crop, m.size, data.ratio); return [x * w, y * h]; };
  const items = !m ? [] : players.filter((p) => p.map && !p.map.end && p.map.act === act && m.pins[p.map.zone]).map((p) => {
    const [x, y] = at(m.pins[p.map.zone]), dead = p.name in died ? died[p.name] : null;
    return { p, x, y, dead, dim: dead == null && !(p.online && p.map.here) };
  });
  const groups = groupNear(items, NEAR * w);
  sync(box.querySelector(".mp-marks"), groups.flatMap((g) => g.items.map((it, i) => ({
    key: `${act}:${it.p.name}`, html: markerHtml(it, i, g.items.length),
    cls: `mp-mark ${it.dim ? "is-dim" : ""} ${it.dead != null ? "is-dead" : ""} ${news.includes(it.p.name) ? "is-news" : ""}`,
    style: { left: `${(100 * g.x) / w}%`, top: `${(100 * g.y) / h}%`, "--c": it.dead != null ? "var(--danger)" : it.p.color, "--share": 1 / Math.sqrt(g.items.length) },
  }))));
  const labels = sync(box.querySelector(".mp-labels"), groups.map((g) => ({
    key: `${act}:${g.items.map((it) => it.p.name).join("+")}`, html: labelHtml(g.items),
    cls: `mp-label ${g.items.every((it) => it.dim) ? "is-dim" : ""}`,
  })));
  const taken = new Set(items.map((it) => it.p.map.zone));
  const icons = m ? Object.entries(m.pins).filter(([z]) => !taken.has(z)).map(([, pin]) => at(pin)) : [];
  const spots = placeLabels(groups.map((g, i) => ({ x: g.x, y: g.y, w: labels[i].offsetWidth, h: labels[i].offsetHeight })), RING * k, { w, h }, icons, ICON * k);
  spots.forEach((s, i) => { labels[i].style.left = `${s.x}px`; labels[i].style.top = `${s.y}px`; });
}
