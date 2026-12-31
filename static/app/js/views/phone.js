// Phone layout (narrow screens): 4 tabs — Players, Race, Endgame, Events — with a bottom
// tab bar. Designs: "Phone" row on the canvas. Each tab links to the player detail page.

import { state, playerList, now } from "../store.js";
import { esc, clockTime, dur } from "../format.js";
import { live, playerClock } from "../live.js";
import { sigilSvg } from "../sigils.js";
import {
  phaseOf, placeOf, inEndgame, gapText, splitText, joinNames, clockMode, actList, actShort, actLabel, endAct, hasWorldMap,
} from "../model.js";
import { playerHref, currentRoute } from "../router.js";
import { patch, slots } from "../ui/dom.js";
import { icon, eventIcon } from "../ui/icons.js";

const ui = { events: "highlights" };
const TITLES = { players: "Players", race: "The Race", endgame: "Endgame", events: "Events" };
const TABS = [
  { id: "players", href: "/", label: "Players", icon: '<path d="M16 19v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 10a3 3 0 1 0 0-6a3 3 0 0 0 0 6ZM22 19v-1a4 4 0 0 0-3-3.9M16 4.1a3 3 0 0 1 0 5.8"></path>' },
  { id: "race", href: "/race", label: "Race", icon: '<path d="M5 21V4M5 4h12l-2.5 4L17 12H5"></path>' },
  { id: "endgame", href: "/endgame", label: "Endgame", icon: '<path d="M9 4L3 6v14l6-2 6 2 6-2V4l-6 2-6-2ZM9 4v14M15 6v14"></path>' },
  { id: "events", href: "/events", label: "Events", icon: '<path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.9 1.9 0 0 0 3.4 0"></path>' },
];

function ranked() {
  const order = (state.summary.lanes || []).map((l) => l.name);
  return playerList().sort((a, b) => {
    const ia = order.indexOf(a.name), ib = order.indexOf(b.name);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
}

// ------------------------------------------------------------------ chrome
function header(tab) {
  const start = state.race.effective_start;
  const online = playerList().filter((p) => p.online).length;
  return `
  <header class="m-header">
    <div class="m-titles"><span class="m-brand">EXILE LAN</span><h1 class="m-title">${TITLES[tab]}</h1></div>
    <sound-control></sound-control>
    <div class="m-clock">
      ${tab === "players"
        ? `<span class="m-small"><span class="dot ${state.connected ? "on" : ""}"></span>${online} online</span>`
        : `<span class="m-small">${clockMode() === "personal" ? "session" : "race time"}</span>`}
      <span class="m-clock-value">${start ? live(start) : "—"}</span>
    </div>
  </header>`;
}

function tabBar(tab) {
  return `
  <nav class="m-tabs" aria-label="Sections">
    ${TABS.map((t) => `
    <a data-link href="${t.href}" class="m-tab" ${t.id === tab ? 'aria-current="page"' : ""}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${t.icon}</svg>${t.label}</a>`).join("")}
  </nav>`;
}

// ------------------------------------------------------------------ Players
function metaLine(p) {
  const st = p.state || {}, z = st.zone, cur = st.endgame?.current;
  if (!z) return "";
  const bits = [];
  if (cur?.stint_start && z.kind !== "subarea") {
    if (cur.kind === "boss") {
      bits.push(`${live(cur.stint_start, cur.time_in)} in fight`);
      if (cur.deaths) bits.push(`${cur.deaths} death${cur.deaths > 1 ? "s" : ""}`);
    } else {
      if (cur.mechanics?.length) bits.push(esc(cur.mechanics.join(" · ")));
      bits.push(live(cur.stint_start, cur.time_in));
    }
    return bits.join(" · ");
  }
  if (p.together?.length) bits.push(`with ${esc(joinNames(p.together))}`);
  else if (z.area_level && z.act < endAct()) bits.push(`area ${z.area_level}`);
  bits.push(`${live(z.entered_at)} in zone`);
  return bits.join(" · ");
}

function banner() {
  // A boss fight in progress, else the latest highlight from the last 10 minutes.
  const fighter = playerList().find((p) => p.online && p.state?.endgame?.current?.kind === "boss" && p.state.endgame.current.stint_start);
  if (fighter) {
    const cur = fighter.state.endgame.current;
    return `<a data-link href="${playerHref(fighter.name)}" class="m-banner">
      ${icon("swords", 22, "var(--boss)")}
      <span class="grow"><b style="color:${fighter.color}">${esc(fighter.name)}</b> is fighting ${esc(cur.label || cur.name)}</span>
      <span class="m-banner-time">${live(cur.stint_start, cur.time_in)}</span>${icon("chevron-right", 16, "var(--muted)", 2.2)}</a>`;
  }
  const ev = state.events.filter((e) => e.highlight).at(-1);
  if (!ev || now() - ev.ts > 600) return "";
  const names = ev.players?.length ? ev.players : [ev.player];
  return `<a data-link href="/events" class="m-banner">
    ${eventIcon(ev, 22)}
    <span class="grow">${names.map((n) => `<b style="color:${state.players[n]?.color || ev.color}">${esc(n)}</b>`).join(" &amp; ")} ${esc(ev.text)}</span>
    <span class="m-banner-time">${clockTime(ev.ts, state.offset)}</span>${icon("chevron-right", 16, "var(--muted)", 2.2)}</a>`;
}

function playersTab() {
  const list = playerList();
  if (!list.length) return '<p class="muted">Waiting for agents… Start the agent on each PC.</p>';
  return `
  ${banner()}
  ${hasWorldMap() ? `<a data-link href="/map" class="m-maplink">${icon("map", 18)} World map ${icon("chevron-right", 16, "var(--muted)", 2.2)}</a>` : ""}
  <ul class="m-list">
    ${list.map((p) => {
      const st = p.state || {}, phase = phaseOf(p);
      return `
      <li><a data-link href="${playerHref(p.name)}" class="m-card ${p.online ? "" : "is-offline"}" style="--c:${p.color}">
        <div class="m-row">${sigilSvg(p, 20)}<span class="m-name">${esc(p.name)}</span>
          <span class="m-label">LVL</span><span class="m-level">${st.character ? st.level : "—"}</span></div>
        <div class="m-row"><span class="phase phase-${phase.kind}">${esc(phase.label)}</span><span class="m-zone">${esc(placeOf(p))}</span></div>
        <div class="m-row m-meta"><span class="grow m-ellipsis">${p.online ? metaLine(p) : '<span class="tag-offline">offline</span>'}</span>
          ${clockMode() === "personal" ? `<span class="m-own">${icon("clock", 15)}${playerClock(p)}</span>` : ""}
          <span class="m-deaths">${icon("skull", 15, "var(--danger)", 2.2)}${st.deaths ?? 0}</span></div>
      </a></li>`;
    }).join("")}
  </ul>`;
}

// ------------------------------------------------------------------ Race
function raceTab() {
  const lanes = state.summary.lanes || [];
  if (!lanes.length) return '<p class="muted">The race starts when the first player enters Act 1.</p>';
  const at = {};
  for (const lane of lanes) {
    const p = state.players[lane.name];
    if (!p) continue;
    const end = endAct();
    const act = lane.done ? end : Math.max(1, Math.min(end - 1, Math.floor(lane.progress * end) + 1));
    (at[act] ||= []).push({ p, lane });
  }
  const rows = [endAct(), ...actList().reverse()].map((a) => {
    const who = at[a] || [];
    const label = actShort(a);
    const cards = who.map(({ p, lane }) => {
      const z = p.state?.zone;
      let where = placeOf(p);
      if (lane.done && z) where = { map: "Mapping", subarea: "Mapping", boss: "Boss fight", hideout: "Hideout" }[z.kind] || (z.kind === "league" ? z.label || z.name : z.name);
      const bits = [];
      if (p.together?.length) bits.push(`with ${joinNames(p.together)}`);
      if (lane.pace?.campaign != null) bits.push(`campaign ${splitText(lane.pace.campaign)}, ${gapText(lane.pace.gap)}`);
      else if (lane.pace) bits.push(gapText(lane.pace.gap));
      return `
      <a data-link href="${playerHref(p.name)}" class="m-card m-race-card ${p.online ? "" : "is-offline"}" style="--c:${p.color}">
        <div class="m-row">${sigilSvg(p, 18)}<span class="m-name small">${esc(p.name)}</span><span class="m-level small">${p.state?.character ? p.state.level : "—"}</span></div>
        <span class="m-meta m-ellipsis"><b class="m-where">${esc(where)}</b>${bits.length ? " · " + esc(bits.join(" · ")) : ""}${clockMode() === "personal" && !lane.done ? ` · ${playerClock(p)}` : ""}</span>
      </a>`;
    }).join("");
    return `
    <li class="m-act ${who.length ? "is-occupied" : ""}">
      <div class="m-act-rail"><span class="m-node">${label}</span></div>
      ${who.length ? `<div class="m-act-cards">${cards}</div>` : ""}
    </li>`;
  }).join("");
  return `<p class="m-note">${clockMode() === "personal" ? "Furthest first · each on their own clock · gap = slower than the fastest time for their last finished act" : "Furthest first · gap = behind the fastest split for their last finished act"}</p><ol class="m-timeline">${rows}</ol>`;
}

// ------------------------------------------------------------------ Endgame
function bars(eg, color) {
  const runs = (eg.runs || []).slice(-8);
  if (!runs.length) return '<span class="m-note">No finished map yet.</span>';
  const max = Math.max(1, ...runs.map((r) => r.time_in || 0));
  return `<div class="m-bars">${runs.map((r) => `
    <div class="m-bar-col"><div class="m-bar ${r.deaths ? "is-dead" : ""}" style="height:${Math.max(4, Math.round(50 * (r.time_in || 0) / max))}px;--c:${color}"></div>
      <span>${r.tier ? "T" + r.tier : "·"}</span></div>`).join("")}</div>`;
}

export function runSummary(p) {
  const st = p.state || {}, z = st.zone || {}, cur = st.endgame?.current;
  if (cur?.stint_start) {
    const tier = cur.kind === "boss" ? "BOSS" : cur.tier ? `T${cur.tier}` : "MAP";
    const note = cur.kind === "boss"
      ? (cur.deaths ? `<span class="is-danger">${cur.deaths} death${cur.deaths > 1 ? "s" : ""} this fight</span>` : "Boss fight")
      : (cur.mechanics?.length ? esc(cur.mechanics.join(" · ")) : "");
    return { tier, name: cur.kind === "boss" ? cur.label || cur.name : cur.name, time: live(cur.stint_start, cur.time_in), note };
  }
  if (z.kind === "league") return { tier: (z.label || "LEAGUE").toUpperCase(), name: z.name, time: live(z.entered_at), note: "" };
  const last = cur ? `last: ${cur.tier ? "T" + cur.tier + " " : ""}${esc(cur.kind === "boss" ? cur.label : cur.name)} ${dur(cur.time_in)}` : "";
  return { tier: z.kind === "hideout" ? "HIDEOUT" : "TOWN", name: z.kind === "hideout" ? "Between maps" : z.name || "—", time: z.entered_at ? live(z.entered_at) : "", note: last };
}

export function egStats(p) {
  const eg = p.state?.endgame || {};
  const avg = eg.runs_total ? eg.map_time / eg.runs_total : null;
  const until = p.online ? now() : p.state?.last_log_at;
  const hours = eg.first_map_at ? Math.max(0.1, (until - eg.first_map_at) / 3600) : null;
  return [
    { v: eg.runs_total || 0, l: "Maps" },
    { v: hours && eg.runs_total ? (eg.runs_total / hours).toFixed(1) : "—", l: "Maps/h" },
    { v: dur(avg), l: "Avg map" },
    { v: eg.highest_tier ? "T" + eg.highest_tier : "—", l: "Best" },
  ];
}

export function endgameBlock(p) {
  const r = runSummary(p);
  return `
  <div class="m-runbox">
    <div class="m-row"><span class="phase phase-map">${esc(r.tier)}</span><span class="m-run grow m-ellipsis">${esc(r.name)}</span><span class="m-runtime">${r.time}</span></div>
    ${r.note ? `<span class="m-meta">${r.note}</span>` : ""}
  </div>
  <div class="m-stats">${egStats(p).map((s) => `<div><b>${esc(s.v)}</b><span>${s.l}</span></div>`).join("")}</div>
  <div class="m-bars-block">
    <span class="m-label">LAST 8 MAPS · TALLER = SLOWER</span>
    ${bars(p.state?.endgame || {}, p.color)}
    <span class="m-note m-legend"><span class="m-dead-swatch"></span>died in that map</span>
  </div>`;
}

function endgameTab() {
  const list = ranked();
  const mappers = list.filter(inEndgame);
  const rest = list.length - mappers.length;
  if (!mappers.length) return '<p class="muted">Nobody is mapping yet.</p>' + (rest ? `<a data-link href="/race" class="m-more"><span class="grow">${rest} player${rest > 1 ? "s" : ""} in the campaign</span><b>See race</b>${icon("chevron-right", 16, "var(--gold)", 2.2)}</a>` : "");
  return `
  ${mappers.map((p) => `
  <a data-link href="${playerHref(p.name)}" class="m-card m-eg-card ${p.online ? "" : "is-offline"}" style="--c:${p.color}">
    <div class="m-row">${sigilSvg(p, 20)}<span class="m-name">${esc(p.name)}</span><span class="m-label">LVL</span><span class="m-level">${p.state?.level ?? "—"}</span></div>
    ${endgameBlock(p)}
  </a>`).join("")}
  ${rest ? `<a data-link href="/race" class="m-more"><span class="grow">${rest} player${rest > 1 ? "s" : ""} still in the campaign</span><b>See race</b>${icon("chevron-right", 16, "var(--gold)", 2.2)}</a>` : ""}`;
}

// ------------------------------------------------------------------ Events
const KIND = {
  boss: ["BOSS FIGHT", "var(--boss)"], death: ["DEATH", "var(--danger)"], act: ["ACT", "var(--gold)"],
  level: ["LEVEL", "var(--gold)"], map: ["MAP", "var(--muted)"], zone: ["ZONE", "var(--muted)"],
  follow: ["CHARACTER", "var(--muted)"], reset: ["CHARACTER", "var(--muted)"],
};

export function eventItem(ev) {
  let [label, color] = KIND[ev.kind] || ["EVENT", "var(--muted)"];
  if (ev.kind === "act") {
    const done = actLabel(ev.done || ev.act - 1).toUpperCase();
    label = ev.act >= endAct() ? "CAMPAIGN FINISHED" : ev.act === 1 ? "CAMPAIGN STARTED"
      : ev.fastest ? `FASTEST ON ${done}` : ev.first ? `FIRST TO FINISH ${done}` : `${done} FINISHED`;
  }
  if (ev.kind === "level" && !ev.highlight) color = "var(--muted)";
  const names = ev.players?.length ? ev.players : [ev.player];
  return `
  <li class="m-event">
    <span class="m-event-icon">${eventIcon(ev, 22)}</span>
    <div class="m-event-body">
      <div class="m-row"><span class="m-event-kind grow" style="color:${color}">${label}</span><span class="m-small">${clockTime(ev.ts, state.offset)}</span></div>
      <span class="m-event-text">${names.map((n) => `<b style="color:${state.players[n]?.color || ev.color}">${esc(n)}</b>`).join(" &amp; ")} <span>${esc(ev.text)}</span></span>
    </div>
  </li>`;
}

function eventsTab() {
  const all = state.events;
  const shown = (ui.events === "highlights" ? all.filter((e) => e.highlight) : all).slice(-60).reverse();
  const toggle = (v, label) => `<button type="button" class="seg-btn" aria-pressed="${ui.events === v}" data-action="m-events" data-value="${v}" data-key="m-events:${v}">${label}</button>`;
  return `
  <div class="seg m-seg" role="group" aria-label="Event filter">${toggle("highlights", "Highlights")}${toggle("all", `All ${all.length}`)}</div>
  <ol class="m-events">${shown.map(eventItem).join("") || `<li class="m-note">${ui.events === "highlights" ? "No highlights yet." : "No events yet."}</li>`}</ol>
  <p class="m-note">Highlights are deaths, boss fights, act firsts, campaign finished and level ${(state.settings?.takeover?.levels || [90, 95, 100]).join(" / ")}. Level-ups, zone changes and map starts are under All.</p>`;
}

// ------------------------------------------------------------------ render
let wired = false;
export function render(root, route) {
  if (root.dataset.view !== "phone") {
    root.innerHTML = "";
    root.dataset.view = "phone";
  }
  if (!wired) {
    wired = true;
    root.addEventListener("click", (e) => {
      const b = e.target.closest('[data-action="m-events"]');
      if (!b || root.dataset.view !== "phone") return;
      ui.events = b.dataset.value;
      render(root, currentRoute());
    });
  }
  const tab = route.tab || "players";
  const s = slots(root, ["header", "main", "tabs"]);
  s.main.className = `m-main m-tab-${tab}`;
  patch(s.header, header(tab));
  patch(s.main, { players: playersTab, race: raceTab, endgame: endgameTab, events: eventsTab }[tab]());
  patch(s.tabs, tabBar(tab));
}
