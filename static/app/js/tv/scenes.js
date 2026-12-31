// TV scenes (HTML for the 1920×1080 stage): The Race, the World map, Endgame, The Night so far, the
// "Latest" ticker, and the full-screen takeover moments. Designs: "TV v2" on the canvas.
// Every scene must fit 1920×1080 with 1–6 players: density adapts to the player count.

import { state, playerList, now } from "../store.js";
import { esc, clockTime, dur, ordinal } from "../format.js";
import { live, playerClock } from "../live.js";
import { sigilSvg } from "../sigils.js";
import {
  inEndgame, gapText, splitText, timeSplit, joinNames, placeOf, clockMode, actList, actShort, actLabel, endAct, otherGame, hasWorldMap,
} from "../model.js";
import { icon, eventIcon } from "../ui/icons.js";
import { showing, racers, MAP_SHELL } from "../world-map.js";

// From the race's game: A1..A10 (PoE 1) or A1..A6 (PoE 2).
const laneLabels = () => [...actList().map(actShort), "END"];   // race lanes
const splitLabels = () => actList().map(actShort);               // act finished

export const SCENE_TITLES = { race: "The Race", map: "World map", endgame: "Endgame", night: "The Night so far" };
export const SCENE_SHORT = { race: "Race", map: "Map", endgame: "Endgame", night: "The Night" };

/** Players in race order (rank from the hub's summary), then anyone not ranked yet. */
function ranked() {
  const order = (state.summary.lanes || []).map((l) => l.name);
  return playerList().filter((p) => !otherGame(p)).sort((a, b) => {   // only players of the race's game
    const ia = order.indexOf(a.name), ib = order.indexOf(b.name);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
}

/** The scenes this race can have: the maps are Path of Exile 2's. */
export const sceneExists = (id) => id !== "map" || hasWorldMap();

/** Is there anything to show in this scene? (for "skip a scene nobody is in") */
export function sceneHasContent(id) {
  const list = playerList();
  if (!list.length) return id === "race";
  if (id === "map") return showing(racers()).why === "live";
  if (id === "endgame") return list.some(inEndgame);
  if (id === "night") return Object.values(state.summary.acts || {}).some((row) => Object.keys(row).length);
  return true;
}

// ------------------------------------------------------------------ header & ticker
function sceneNav(nav) {
  return `<nav class="tv-nav" aria-label="TV scenes">
      ${nav.map((s) => `
      <div class="tv-nav-item ${s.current ? "is-current" : ""}">
        <span>${esc(SCENE_SHORT[s.id])}</span>
        <div class="tv-nav-track"><div class="tv-nav-fill" data-scene="${s.id}" style="width:0%"></div></div>
      </div>`).join("")}
    </nav>`;
}

function clock() {
  const start = state.race.effective_start;
  return `<div class="tv-clock"><span class="tv-label">${clockMode() === "personal" ? "SESSION" : "RACE TIME"}</span>
      <span class="tv-clock-value">${start ? live(start) : "—"}</span></div>`;
}

export function header(title, nav) {
  return `
  <header class="tv-header">
    <div class="tv-titles"><div class="tv-brand">EXILE LAN</div><h1 class="tv-title">${esc(title)}</h1></div>
    <div class="tv-spacer"></div>
    ${sceneNav(nav)}
    ${clock()}
  </header>`;
}

function who(ev) {
  const names = ev.players?.length ? ev.players : [ev.player];
  return names.map((n) => `<b style="color:${state.players[n]?.color || ev.color}">${esc(n)}</b>`).join(" &amp; ");
}

export function ticker(count) {
  if (!count) return "";
  const items = state.events.filter((e) => e.highlight).slice(-count).reverse();
  return `
  <footer class="tv-footer">
    <span class="tv-footer-label">LATEST</span>
    <div class="tv-ticker">
      ${items.map((ev) => `
      <div class="tv-tick">
        ${eventIcon(ev, 34)}
        <span class="tv-tick-text">${who(ev)} ${esc(ev.text)}</span>
        <span class="tv-tick-time">${clockTime(ev.ts, state.offset)}</span>
      </div>`).join("") || '<span class="muted">Deaths, boss fights and records will show up here.</span>'}
    </div>
  </footer>`;
}

// ------------------------------------------------------------------ World map
/** The whole screen, header and players included; tv.js fills it (see world-map.js). A banner
 *  takes the place of the scene names. */
export function map(nav) {
  return `
  <div class="mp-page mp-tv">
    <header class="mp-top"><h1 class="mp-title" data-slot="title"></h1><span class="mp-note" data-slot="note"></span>
      <div class="mp-tv-nav">${sceneNav(nav)}</div><div class="mp-news-slot" data-slot="notice"></div>${clock()}</header>
    ${MAP_SHELL}
    <div class="mp-strip" data-slot="strip"></div>
  </div>`;
}

// ------------------------------------------------------------------ The Race
export function race() {
  const lanes = state.summary.lanes || [];
  const byName = Object.fromEntries(lanes.map((l) => [l.name, l]));
  const list = ranked();
  if (!list.length) return `<div class="tv-waiting">Waiting for players…<span>Start the agent on each PC.</span></div>`;
  const n = list.length;
  const laneH = Math.min(128, Math.floor((760 - 14 * n) / n));
  const currentActs = new Set(list.map((p) => p.state?.zone?.act).filter((a) => a >= 1 && a < endAct()));
  const heads = laneLabels().map((l, i) => `<div class="tv-act ${l === "END" ? "is-end" : currentActs.has(i + 1) ? "is-lit" : ""}">${l}</div>`).join("");
  const segs = laneLabels().map((l) => `<div class="tv-seg ${l === "END" ? "is-end" : ""}"></div>`).join("");
  const rows = list.map((p, i) => {
    const lane = byName[p.name] || { progress: 0, rank: i + 1 };
    const st = p.state || {}, z = st.zone;
    const pos = (lane.progress * 100).toFixed(2) + "%";
    const shift = lane.progress > 0.75 ? "-100%" : lane.progress < 0.25 ? "0" : "-50%";
    let where = placeOf(p), pace = "";
    if (lane.done && z) where = { map: "Mapping", subarea: "Mapping", boss: "Boss fight", hideout: "Hideout" }[z.kind] || (z.kind === "league" ? z.label || z.name : z.name);
    if (lane.pace?.campaign != null) pace = `campaign ${splitText(lane.pace.campaign)}, ${gapText(lane.pace.gap)}`;
    else if (lane.pace?.act) pace = `${actShort(lane.pace.act)} ${gapText(lane.pace.gap)}`;
    const party = p.together?.length ? `<span class="tv-party">${icon("link", 26)} with ${esc(joinNames(p.together))}</span>` : "";
    return `
    <div class="tv-lane ${p.online ? "" : "is-offline"}" style="--c:${p.color};--pos:${pos};--shift:${shift};height:${laneH}px">
      <div class="tv-rank">${lane.rank || i + 1}</div>
      <div class="tv-who">
        ${sigilSvg(p, 48)}
        <div class="tv-who-text">
          <div class="tv-name">${esc(p.name)}</div>
          <div class="tv-sub">${p.online ? esc(st.class || "—") : '<span class="tv-offline">offline</span>'}${clockMode() === "personal" ? `<span class="tv-own">${icon("clock", 26)}${playerClock(p)}</span>` : ""}${party}</div>
        </div>
      </div>
      <div class="tv-track">
        <div class="tv-segs">${segs}</div>
        <div class="tv-fill"></div>
        <span class="tv-marker">${sigilSvg(p, 44, { outline: "#0d0b09" })}</span>
        <div class="tv-lane-label">${esc(where)}${pace ? ` <span class="muted">· ${esc(pace)}</span>` : ""}</div>
      </div>
      <div class="tv-level">${st.character ? st.level : "—"}</div>
      <div class="tv-deaths">${icon("skull", 30, "var(--danger)")}${st.deaths ?? 0}</div>
    </div>`;
  }).join("");
  return `
  <div class="tv-race ${n >= 6 ? "is-dense" : ""}">
    <div class="tv-race-head">
      <div></div><div class="tv-label">PLAYER</div><div class="tv-acts">${heads}</div>
      <div class="tv-label right">LEVEL</div><div class="tv-label right">DEATHS</div>
    </div>
    ${rows}
  </div>`;
}

// ------------------------------------------------------------------ Endgame
function runBox(p, size) {
  const st = p.state || {}, z = st.zone || {}, cur = st.endgame?.current;
  let tier, title, time = "", chips = [], deaths = "";
  if (cur?.stint_start) {
    tier = cur.kind === "boss" ? "BOSS" : cur.tier ? `T${cur.tier}` : "MAP";
    title = cur.kind === "boss" ? cur.label || cur.name : cur.name;
    time = live(cur.stint_start, cur.time_in);
    chips = cur.mechanics || [];
    if (cur.kind === "boss" && cur.deaths) deaths = `${cur.deaths} death${cur.deaths > 1 ? "s" : ""} this fight`;
    else if (cur.deaths) deaths = `${cur.deaths} death${cur.deaths > 1 ? "s" : ""} this map`;
  } else if (z.kind === "league") {
    tier = (z.label || "LEAGUE").toUpperCase(); title = z.name; time = live(z.entered_at);
  } else {
    tier = z.kind === "hideout" ? "HIDEOUT" : "TOWN"; title = z.kind === "hideout" ? "Between maps" : z.name || "—";
    time = z.entered_at ? live(z.entered_at) : "";
    if (cur) chips = [`last: ${cur.tier ? "T" + cur.tier + " " : ""}${cur.kind === "boss" ? cur.label : cur.name} ${dur(cur.time_in)}`];
  }
  return `
  <div class="tv-runbox">
    <div class="tv-runline">
      <span class="tv-tier">${esc(tier)}</span>
      <span class="tv-runname">${esc(title)}</span>
      <div class="tv-spacer"></div>
      ${size !== "full" && deaths ? `<span class="tv-run-deaths">${icon("skull", 30, "currentColor")}${esc(String(cur?.deaths || ""))}</span>` : ""}
      ${time ? `${icon("clock", size === "full" ? 36 : 30, "var(--muted)")}<span class="tv-runtime">${time}</span>` : ""}
    </div>
    ${size === "full" && (chips.length || deaths) ? `<div class="tv-chips">
      ${chips.map((c) => `<span class="tv-chip">${esc(c)}</span>`).join("")}
      ${deaths ? `<span class="tv-run-deaths">${icon("skull", 28, "currentColor")}${esc(deaths)}</span>` : ""}
    </div>` : ""}
  </div>`;
}

function mapperCard(p, size) {
  const st = p.state || {}, eg = st.endgame || {};
  const avg = eg.runs_total ? eg.map_time / eg.runs_total : null;
  const until = p.online ? now() : st.last_log_at;
  const hours = eg.first_map_at ? Math.max(0.1, (until - eg.first_map_at) / 3600) : null;
  const stats = [
    { v: eg.runs_total || 0, l: "Maps" },
    { v: hours && eg.runs_total ? (eg.runs_total / hours).toFixed(1) : "—", l: "Maps / hour" },
    { v: dur(avg), l: "Avg map" },
    { v: eg.highest_tier ? "T" + eg.highest_tier : "—", l: "Best tier" },
  ];
  let extra = "";
  if (size === "full") {
    const runs = (eg.runs || []).slice(-8);
    const max = Math.max(1, ...runs.map((r) => r.time_in || 0));
    const split = timeSplit(p);
    extra = `
    <div class="tv-eg-extra">
      <div class="tv-eg-block">
        <div class="tv-eg-block-head"><span class="tv-label">LAST ${runs.length || 8} MAPS</span><span class="tv-hint">taller = slower</span></div>
        <div class="tv-bars">${runs.map((r) => `
          <div class="tv-bar-col">
            ${r.deaths ? icon("skull", 26, "var(--danger)", 2.2) : ""}
            <div class="tv-bar ${r.deaths ? "is-dead" : ""}" style="height:${Math.max(8, Math.round(110 * (r.time_in || 0) / max))}px"></div>
            <span class="tv-bar-tier">${r.tier ? "T" + r.tier : "·"}</span>
          </div>`).join("") || '<span class="tv-hint">No finished map yet</span>'}</div>
      </div>
      <div class="tv-eg-block">
        <span class="tv-label">TIME SPLIT</span>
        <div class="tv-split-bar">${split.map((s) => s.pct ? `<div style="width:${s.pct}%;background:${s.color}"></div>` : "").join("")}</div>
        <div class="tv-split-legend">${split.map((s) => `
          <div class="tv-split-item"><span class="swatch" style="background:${s.color}"></span><span class="grow">${s.label}</span><b>${s.pct}%</b></div>`).join("")}</div>
      </div>
    </div>`;
  }
  return `
  <section class="tv-eg-card is-${size} ${p.online ? "" : "is-offline"}" style="--c:${p.color}">
    <div class="tv-eg-top">
      ${sigilSvg(p, size === "full" ? 52 : 44)}
      <h2 class="tv-eg-name">${esc(p.name)}</h2>
      <span class="tv-eg-class">${p.online ? esc(st.class || "") : '<span class="tv-offline">offline</span>'}</span>
      <div class="tv-spacer"></div>
      <span class="tv-label">LVL</span><span class="tv-eg-level">${st.level ?? "—"}</span>
    </div>
    ${runBox(p, size)}
    <div class="tv-stats">${(size === "mini" ? stats.slice(0, 2).concat(stats[3]) : stats).map((s) => `
      <div class="tv-stat"><span class="tv-stat-v">${esc(s.v)}</span><span class="tv-stat-l">${s.l}</span></div>`).join("")}</div>
    ${extra}
  </section>`;
}

export function endgame() {
  const ordered = ranked();
  const mappers = ordered.filter(inEndgame);
  const campaigners = ordered.filter((p) => !inEndgame(p));
  const size = mappers.length <= 2 ? "full" : mappers.length <= 4 ? "compact" : "mini";
  const cols = mappers.length === 1 ? 1 : size === "mini" ? 3 : 2;
  return `
  <div class="tv-endgame">
    <div class="tv-eg-grid" style="grid-template-columns:repeat(${cols}, minmax(0, 1fr))">
      ${mappers.map((p) => mapperCard(p, size)).join("")}
    </div>
    ${campaigners.length ? `
    <div class="tv-still">
      <span class="tv-label">STILL IN THE CAMPAIGN</span>
      ${campaigners.map((p) => `<div class="tv-still-item">${sigilSvg(p, 30)}<b style="color:${p.color}">${esc(p.name)}</b>
        <span class="muted">${p.state?.zone?.act ? `Act ${p.state.zone.act} · ` : ""}lvl ${p.state?.level ?? "—"}</span></div>`).join("")}
    </div>` : ""}
  </div>`;
}

// ------------------------------------------------------------------ The Night so far
function recordValue(r) {
  return r.format === "duration" ? (r.value >= 3600 ? splitText(r.value) : dur(r.value)) : String(r.value);
}

export function night() {
  const list = ranked();
  const acts = state.summary.acts || {};
  const rowH = list.length >= 6 ? 66 : list.length === 5 ? 78 : 84;
  const rows = list.map((p) => {
    const row = acts[p.name] || {};
    const cells = splitLabels().map((_, i) => {
      const v = row[String(i + 1)];
      if (!v) return '<div class="tv-cell is-empty"><span class="v">—</span></div>';
      const fastest = v.gap <= 0;
      return `<div class="tv-cell ${fastest ? "is-fastest" : ""}"><span class="v">${splitText(v.t)}</span><span class="sub">${gapText(v.gap)}</span></div>`;
    }).join("");
    return `<div class="tv-night-row ${p.online ? "" : "is-offline"}" style="height:${rowH}px">
      <div class="tv-night-who">${sigilSvg(p, 34)}<span style="color:${p.color}">${esc(p.name)}</span></div>${cells}</div>`;
  }).join("");
  const records = (state.summary.records || []).slice(0, 4);
  return `
  <div class="tv-night ${list.length >= 5 ? "is-dense" : ""}">
    <section class="tv-night-splits">
      <div class="tv-section-head"><h2 class="tv-label">ACT SPLITS</h2><span class="tv-hint">when each act was finished · ${clockMode() === "personal" ? "each player’s own time" : "time from race start"} · gap to the fastest below</span></div>
      <div class="tv-night-table" style="--cols:${actList().length}">
        <div class="tv-night-row tv-night-head"><span></span>${splitLabels().map((l) => `<span>${l}</span>`).join("")}</div>
        ${rows}
      </div>
    </section>
    ${records.length ? `
    <section class="tv-records">
      <h2 class="tv-label">TONIGHT’S RECORDS</h2>
      <div class="tv-record-grid" style="grid-template-columns:repeat(${records.length}, minmax(0, 1fr))">
        ${records.map((r) => {
          const ps = r.players.map((n) => state.players[n]).filter(Boolean);
          const first = ps[0] || {};
          return `
          <div class="tv-record">
            <span class="tv-record-label">${esc(r.label)}</span>
            <div class="tv-record-line">${sigilSvg(first, 36)}
              <span class="tv-record-name" style="color:${first.color || "var(--text)"}">${esc(joinNames(r.players))}</span>
              <div class="tv-spacer"></div><span class="tv-record-value">${esc(recordValue(r))}</span></div>
          </div>`;
        }).join("")}
      </div>
    </section>` : ""}
  </div>`;
}

// ------------------------------------------------------------------ takeover moments
const MOMENT_ICON = {
  boss_start: "swords", boss_death: "skull", map_death: "skull", death: "skull",
  act_first: "flag", act_fastest: "flag", campaign_done: "flag", level: "up",
};

function headlineSize(text) {
  const n = text.length;
  return n <= 14 ? 160 : n <= 20 ? 128 : n <= 28 ? 100 : 80;
}

function stat(value, label, cls = "") {
  return `<div class="tv-m-stat"><span class="tv-m-value ${cls}">${value}</span><span class="tv-m-label">${esc(label)}</span></div>`;
}

/** Full-screen moment (header + body). `left` = seconds until the rotation resumes. */
export function moment(m, left, total, nextTitle) {
  const ps = (m.players || []).map((n) => state.players[n]).filter(Boolean);
  const p = ps[0] || { color: "var(--gold)", state: {} };
  const st = p.state || {}, cur = st.endgame?.current;
  const start = state.race.effective_start;
  const names = ps.map((q) => `<span style="color:${q.color}">${esc(q.name)}</span>`).join('<span class="tv-m-amp"> &amp; </span>');
  let headline, plain, stats = [];
  const runLive = cur && cur.stint_start ? live(cur.stint_start, cur.time_in) : null;

  switch (m.kind) {
    case "boss_start":
      plain = `${p.name} vs ${m.target}`;
      headline = `${names}<span class="tv-m-vs">vs</span><span>${esc(m.target || "")}</span>`;
      stats = [
        stat(runLive || "0:00", "in the fight"),
        stat(`${icon("skull", 72, "currentColor", 1.8)}${cur?.kind === "boss" ? cur.deaths || 0 : 0}`, "deaths this fight", "is-danger"),
        m.attempt ? stat(ordinal(m.attempt), "boss attempt tonight") : "",
      ];
      break;
    case "boss_death":
      plain = `${p.name} vs ${m.target}`;
      headline = `${names}<span class="tv-m-vs">vs</span><span>${esc(m.target || "")}</span>`;
      stats = [
        stat(`${icon("skull", 72, "currentColor", 1.8)}${m.run_deaths || 1}`, "deaths this fight", "is-danger"),
        stat(runLive || "—", "in the fight"),
        stat(String(st.deaths ?? "—"), "deaths tonight"),
      ];
      break;
    case "map_death":
    case "death":
      plain = p.name || "";
      headline = names;
      stats = [
        stat(esc(m.target || "—"), m.kind === "map_death" ? `T${m.tier} map` : "zone", "is-text"),
        stat(`${icon("skull", 72, "currentColor", 1.8)}${st.deaths ?? 1}`, "deaths tonight", "is-danger"),
        stat(String(st.level ?? "—"), "level"),
      ];
      break;
    case "act_first":
      plain = ps.map((q) => q.name).join(" & ");
      headline = names;
      stats = [
        stat(start ? splitText(m.ts - start) : "—", "race time"),
        stat(esc(m.target || actLabel(m.act + 1)), "now in", "is-text"),
        stat(String(st.level ?? "—"), "level"),
      ];
      break;
    case "act_fastest":
      plain = p.name || "";
      headline = names;
      stats = [
        stat(splitText(m.t), "their time"),
        m.prev ? stat(gapText(m.prev_t - m.t).replace("+", ""), `faster than ${m.prev}`) : stat(esc(m.target || actLabel(m.act + 1)), "now in", "is-text"),
        stat(String(st.level ?? "—"), "level"),
      ];
      break;
    case "campaign_done": {
      plain = p.name || "";
      headline = names;
      const t = m.t ?? state.summary.acts?.[p.name]?.[String(actList().length)]?.t;
      stats = [
        stat(ordinal(m.place || 1), "to finish"),
        stat(t != null ? splitText(t) : "—", clockMode() === "personal" ? "their campaign time" : "campaign time"),
        stat(`${icon("skull", 72, "currentColor", 1.8)}${st.deaths ?? 0}`, "deaths", "is-danger"),
      ];
      break;
    }
    case "level": {
      plain = p.name || "";
      headline = names;
      const t = state.summary.levels?.[p.name]?.[String(m.level)]?.t;
      stats = [
        stat(String(m.level), "level"),
        stat(t != null ? splitText(t) : start ? splitText(m.ts - start) : "—", clockMode() === "personal" ? "their time" : "race time"),
        stat(esc(st.class || m.target || "—"), "class", "is-text"),
      ];
      break;
    }
    default:
      plain = p.name || ""; headline = names;
  }
  const size = headlineSize(plain);
  const pct = total ? Math.max(0, Math.min(100, 100 * (1 - left / total))) : 0;
  return {
    header: `
    <header class="tv-header tv-m-header">
      <div class="tv-brand">EXILE LAN</div>
      <div class="tv-m-clock"><span class="tv-label">${clockMode() === "personal" ? "SESSION" : "RACE TIME"}</span><span>${start ? live(start) : "—"}</span></div>
    </header>`,
    main: `
    <div class="tv-moment" style="--c:${p.color}">
      <div class="tv-m-title">${icon(MOMENT_ICON[m.kind] || "flag", 44, "currentColor", 1.8)}${esc(m.title)}</div>
      <div class="tv-m-headline">
        ${ps.length === 1 ? sigilSvg(p, 120) : ""}
        <h1 style="font-size:${size}px">${headline}</h1>
      </div>
      <div class="tv-m-stats">${stats.join("")}</div>
    </div>`,
    footer: `
    <footer class="tv-footer tv-m-footer">
      <span class="tv-m-back">Back to ${esc(nextTitle)} in ${Math.ceil(left)} s</span>
      <div class="tv-m-progress"><div style="width:${pct.toFixed(1)}%"></div></div>
    </footer>`,
  };
}
