// Desktop dashboard (second monitor) — "Desktop v2" on the Design canvas.
// Sections: header, players, campaign race + events, endgame, splits.
// Each section redraws only when its own HTML changes (ui/dom.js).

import { state, playerList, actions, guideFor } from "../store.js";
import { esc, clockTime } from "../format.js";
import { live, playerClock } from "../live.js";
import { sigilSvg } from "../sigils.js";
import {
  phaseOf, placeOf, characterLine, inEndgame, runTime, gapText, splitText, conflictOf,
  timeSplit, joinNames, clockMode, actList, actShort, endAct, otherGame, gameShort,
} from "../model.js";
import { playerHref, guideHref, guideEditHref } from "../router.js";
import { patch, slots } from "../ui/dom.js";
import { icon, eventIcon } from "../ui/icons.js";
import { openPicker, refreshPicker } from "../ui/picker.js";
import { openSettings } from "../ui/settings.js";
import { dur } from "../format.js";

// UI choices that survive redraws (not shared with other screens)
const ui = {
  events: "highlights",        // highlights | all
  splits: "acts",              // acts | levels
  expanded: new Set(),         // endgame rows with details open
  menuOpen: false,
};

// Lane cells: A1..A10 + END in PoE 1, A1..A6 + END in PoE 2 (from the race's game).
const laneLabels = () => [...actList().map(actShort), "END"];

// ------------------------------------------------------------------ header
function header() {
  const list = playerList();
  const online = list.filter((p) => p.online).length;
  const start = state.race.effective_start;
  const manual = state.race.mode === "manual";
  return `
  <header class="d-header">
    <div class="d-brand">EXILE LAN</div>
    <div class="d-clock" title="${clockMode() === "personal" ? "Time since the first player started. Each player has their own clock." : "Race clock"}"><span class="d-label">${clockMode() === "personal" ? "SESSION" : "RACE TIME"}</span>
      <span class="d-clock-value">${start ? live(start) : manual ? "Not started" : "—"}</span></div>
    <div class="d-spacer"></div>
    <div class="d-online"><span class="dot ${state.connected ? "on" : ""}"></span>
      <span><b>${online} of ${list.length}</b> online${state.hubUrl ? " · " + esc(state.hubUrl) : ""}</span></div>
    <div class="d-actions">
      <details class="menu" ${ui.menuOpen ? "open" : ""} data-action="menu">
        <summary class="btn" data-key="race-menu">Race ${icon("chevron", 16)}</summary>
        <div class="menu-pop" role="menu">
          <button type="button" role="menuitem" class="menu-item" data-action="race-start">Start race now
            <small>The clock starts now; earlier splits are ignored</small></button>
          <button type="button" role="menuitem" class="menu-item" data-action="race-auto" ${manual ? "" : "disabled"}>Auto start
            <small>Clock starts when the first player enters Act 1</small></button>
          <button type="button" role="menuitem" class="menu-item danger" data-action="race-reset">Reset race…
            <small>Clears the clock, splits and event history</small></button>
          <a role="menuitem" class="menu-item" href="/classic">Classic view</a>
        </div>
      </details>
      <a class="btn" data-link href="${guideEditHref()}">${icon("book")} Guides</a>
      <a class="btn btn-primary" href="/tv" target="_blank" rel="noopener">${icon("tv")} Open TV view</a>
      <button type="button" class="btn btn-icon" data-action="settings" data-key="settings" aria-label="TV and race settings">${icon("gear", 20)}</button>
    </div>
  </header>`;
}

// ------------------------------------------------------------------ players
function cardMeta(p) {
  const st = p.state || {}, z = st.zone, eg = st.endgame || {}, cur = eg.current;
  if (!z) return "";
  if (cur?.stint_start && z.kind !== "subarea") {
    const bits = [];
    if (cur.mechanics?.length) bits.push(esc(cur.mechanics.join(" · ")));
    bits.push(`${live(cur.stint_start, cur.time_in)} in ${cur.kind === "boss" ? "fight" : "map"}`);
    if (cur.kind === "boss" && cur.deaths) bits.push(`${cur.deaths} death${cur.deaths > 1 ? "s" : ""}`);
    return bits.join(" · ");
  }
  const bits = [];
  if (cur?.kind === "boss" && z.kind === "boss") bits.push(esc(z.name));
  if (z.area_level && (z.act < endAct() || z.kind === "league")) bits.push(`area ${z.area_level}`);
  bits.push(`${live(z.entered_at)} in zone`);
  return bits.join(" · ");
}

function cardTag(p) {
  const st = p.state || {}, z = st.zone;
  if (p.together?.length) return `<span class="card-tag is-party">${icon("link", 16)} with ${esc(joinNames(p.together))}</span>`;
  if (z && z.act < endAct() && !z.waypoint && st.last_waypoint) return `<span class="card-tag">${icon("pin", 16)} WP: ${esc(st.last_waypoint)}</span>`;
  return "";
}

function playerCard(p) {
  const st = p.state || {};
  const phase = phaseOf(p);
  const conflict = conflictOf(p);
  const warn = !conflict ? "" : conflict.kind === "same"
    ? `Same character as ${esc(joinNames(conflict.with))}’s card`
    : `${esc(conflict.by)}’s card is pinned to ${esc(conflict.character)}, from this log`;
  return `
  <article class="card ${p.online ? "" : "is-offline"}" style="--c:${p.color}">
    <div class="card-top">
      ${sigilSvg(p, 24)}
      <h3 class="card-name"><a data-link href="${playerHref(p.name)}">${esc(p.name)}</a></h3>
      <div class="card-level"><span class="d-label">LVL</span><span class="card-level-value">${st.character ? st.level : "—"}</span></div>
    </div>
    <button type="button" class="card-char ${conflict ? "is-conflict" : ""}" aria-haspopup="dialog"
      data-action="pick" data-player="${esc(p.name)}" data-key="pick:${esc(p.name)}"
      aria-label="Character followed for ${esc(p.name)}: ${esc(characterLine(p))}. Change">
      <span class="card-char-name">${esc(characterLine(p))}</span>
      <span class="chip">${st.follow_mode === "manual" ? "PINNED" : "AUTO"}</span>
      ${icon("chevron", 16)}
    </button>
    ${warn ? `<div class="card-warn">${icon("warn", 18)}<span>${warn}</span></div>` : ""}
    ${otherGame(p) ? `<div class="card-warn">${icon("warn", 18)}<span>This agent reads a ${gameShort(p.state.game)} log; the race is ${gameShort(state.game.id)}. Not in the race: run the agent with <code>--game ${state.game.id}</code>, or change the game in the settings.</span></div>` : ""}
    <div class="card-where-block">
      <div class="card-where">
        <span class="phase phase-${phase.kind}">${esc(phase.label)}</span>
        <span class="card-zone">${esc(placeOf(p))}</span>
      </div>
      <span class="card-meta muted">${cardMeta(p)}</span>
    </div>
    <div class="card-foot">
      ${clockMode() === "personal" ? `<span class="card-clock" title="Their own time">${icon("clock", 16)}${playerClock(p)}</span>` : ""}
      <span class="card-deaths">${icon("skull", 18, "var(--danger)")} ${st.deaths ?? 0} <span class="muted">deaths</span></span>
      ${cardTag(p)}
      ${p.online ? "" : '<span class="tag-offline">offline</span>'}
      ${guideFor(p.name) ? `<a class="card-guide" data-link href="${guideHref(p.name)}" title="Leveling guide for ${esc(p.name)}">${icon("book", 16)} Guide</a>` : ""}
    </div>
  </article>`;
}

function playersSection() {
  const list = playerList();
  return `
  <section aria-labelledby="h-players" class="d-section">
    <h2 id="h-players" class="d-h2">Players</h2>
    <div class="cards">
      ${list.length ? list.map(playerCard).join("") : '<p class="muted">Waiting for agents… Start <code>start_agent.bat</code> on each PC.</p>'}
    </div>
  </section>`;
}

// ------------------------------------------------------------------ campaign race
function laneLabel(p, lane) {
  const z = p.state?.zone;
  let where = placeOf(p);
  if (lane.done && z) {
    where = { map: "Mapping", boss: "Boss fight", hideout: "Hideout", subarea: "Mapping" }[z.kind]
      || (z.kind === "league" ? z.label || z.name : z.name);
  }
  let pace = "";
  if (lane.pace?.campaign != null) pace = `campaign ${splitText(lane.pace.campaign)}, ${gapText(lane.pace.gap)}`;
  else if (lane.pace?.act) pace = `A${lane.pace.act} ${gapText(lane.pace.gap)}`;
  return { where, pace };
}

function raceSection() {
  const lanes = (state.summary.lanes || []).filter((l) => state.players[l.name]);
  const currentActs = new Set(lanes.map((l) => state.players[l.name].state?.zone?.act).filter((a) => a >= 1 && a < endAct()));
  const heads = laneLabels().map((l, i) =>
    `<span class="lane-head ${l === "END" ? "is-end" : currentActs.has(i + 1) ? "is-lit" : ""}">${l}</span>`).join("");
  const segs = laneLabels().map((l) => `<div class="lane-seg ${l === "END" ? "is-end" : ""}"></div>`).join("");
  const rows = lanes.map((lane) => {
    const p = state.players[lane.name];
    const pos = (lane.progress * 100).toFixed(2) + "%";
    const shift = lane.progress > 0.75 ? "-100%" : lane.progress < 0.25 ? "0" : "-50%";
    const { where, pace } = laneLabel(p, lane);
    return `
    <div class="lane ${p.online ? "" : "is-offline"}" style="--c:${p.color};--pos:${pos};--shift:${shift}">
      <div class="lane-who">
        <span class="lane-rank">${lane.rank}</span>
        ${sigilSvg(p, 18)}
        <span class="lane-name">${esc(p.name)}</span>
      </div>
      <div class="lane-track">
        <div class="lane-segs">${segs}</div>
        <div class="lane-fill"></div>
        <span class="lane-marker">${sigilSvg(p, 22, { outline: "#0d0b09" })}</span>
        <div class="lane-label">${esc(where)}${pace ? ` <span class="muted">· ${esc(pace)}</span>` : ""}${clockMode() === "personal" && !lane.done ? ` <span class="muted">·</span> ${playerClock(p)}` : ""}</div>
      </div>
      <span class="lane-level">${p.state?.character ? p.state.level : "—"}</span>
    </div>`;
  }).join("");
  return `
  <section aria-labelledby="h-race" class="panel race-panel">
    <div class="panel-head">
      <h2 id="h-race" class="d-h2">Campaign race</h2>
      <span class="muted">${clockMode() === "personal" ? "each player on their own clock · gap = slower than the fastest time for their last finished act" : "gap = behind the fastest split for their last finished act"}</span>
    </div>
    <div class="scroll-x">
      <div class="lanes">
        <div class="lane lane-header"><span></span><div class="lane-heads">${heads}</div><span class="d-label lane-lvl-head">LVL</span></div>
        ${rows || '<p class="muted">The race starts when the first player enters Act 1.</p>'}
      </div>
    </div>
  </section>`;
}

// ------------------------------------------------------------------ events
function eventWho(ev) {
  const names = ev.players?.length ? ev.players : [ev.player];
  return names.map((n) => `<b style="color:${state.players[n]?.color || ev.color || "var(--text)"}">${esc(n)}</b>`)
    .join(names.length === 2 ? " &amp; " : ", ");
}

function eventsSection() {
  const all = state.events;
  const shown = (ui.events === "highlights" ? all.filter((e) => e.highlight) : all).slice(-40).reverse();
  const toggle = (value, label) => `<button type="button" class="seg-btn" aria-pressed="${ui.events === value}"
    data-action="events" data-value="${value}" data-key="events:${value}">${label}</button>`;
  return `
  <section aria-labelledby="h-events" class="panel events-panel">
    <div class="panel-head">
      <h2 id="h-events" class="d-h2">Events</h2>
      <div class="d-spacer"></div>
      <div class="seg" role="group" aria-label="Event filter">
        ${toggle("highlights", "Highlights")}${toggle("all", `All ${all.length}`)}
      </div>
    </div>
    <ol class="feed">
      ${shown.map((ev) => `
      <li class="feed-item ${ev.kind}">
        ${eventIcon(ev)}
        <span class="feed-text">${eventWho(ev)} <span>${esc(ev.text)}</span></span>
        <span class="feed-time">${clockTime(ev.ts, state.offset)}</span>
      </li>`).join("") || `<li class="feed-empty muted">${ui.events === "highlights" ? "No highlights yet." : "No events yet."}</li>`}
    </ol>
    <p class="muted feed-note">Highlights: deaths, boss fights, act firsts, campaign finished, levels ${(state.settings?.takeover?.levels || [90, 95, 100]).join(" / ")}. Level-ups, zone changes and map starts are under All.</p>
  </section>`;
}

// ------------------------------------------------------------------ endgame
function rankOrder() {
  const order = (state.summary.lanes || []).map((l) => l.name);
  return (a, b) => {
    const ia = order.indexOf(a.name), ib = order.indexOf(b.name);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  };
}

function nowCell(p) {
  const st = p.state || {}, z = st.zone, cur = st.endgame?.current;
  if (!z) return "—";
  if (!p.online) return '<span class="muted">offline</span>';
  if (cur?.stint_start) {
    const badge = cur.kind === "boss" ? "BOSS" : cur.tier ? `T${cur.tier}` : "MAP";
    const note = cur.kind === "boss"
      ? (cur.deaths ? `<span class="eg-note is-danger">${cur.deaths} death${cur.deaths > 1 ? "s" : ""} this fight</span>` : "")
      : (cur.mechanics?.length ? `<span class="eg-note">${esc(cur.mechanics.join(" · "))}</span>` : "");
    return `<span class="phase phase-map">${badge}</span>
      <span class="eg-run">${esc(cur.kind === "boss" ? cur.label || cur.name : cur.name)}</span>
      <span class="muted">${live(cur.stint_start, cur.time_in)}</span>${note}`;
  }
  const phase = phaseOf(p);
  if (z.kind === "league") return `<span class="phase phase-league">${esc(phase.label)}</span><span class="eg-run">${esc(z.name)}</span>`;
  const last = cur ? ` <span class="muted">· last: ${cur.tier ? "T" + cur.tier + " " : ""}${esc(cur.kind === "boss" ? cur.label : cur.name)} ${dur(cur.time_in)}</span>` : "";
  return `<span class="eg-run muted">${z.kind === "hideout" ? "Hideout" : esc(z.name)}</span>${last}`;
}

function details(p) {
  const eg = p.state?.endgame || {};
  const runs = (eg.runs || []).slice(-8);
  const max = Math.max(1, ...runs.map((r) => r.time_in || 0));
  const bars = runs.map((r) => `
    <div class="bar-col" title="${esc(r.name)} — ${dur(r.time_in)}${r.deaths ? `, ${r.deaths} death(s)` : ""}${r.mechanics?.length ? " — " + esc(r.mechanics.join(", ")) : ""}">
      ${r.deaths ? icon("skull", 16, "var(--danger)", 2.2) : ""}
      <div class="bar ${r.deaths ? "is-dead" : ""}" style="height:${Math.max(6, Math.round(100 * (r.time_in || 0) / max))}px"></div>
      <span class="bar-tier">${r.tier ? "T" + r.tier : "·"}</span>
      <span class="bar-time">${dur(r.time_in)}</span>
    </div>`).join("");
  const split = timeSplit(p);
  const league = Object.entries(eg.league_time || {}).sort((a, b) => b[1] - a[1])
    .map(([k, v]) => `${esc(k)} ${dur(v)}`).join(" · ");
  return `
  <div class="eg-details" id="details-${esc(p.name)}">
    <div class="eg-block">
      <div class="eg-block-head"><span class="d-label">LAST ${runs.length} MAPS · OLDEST → NEWEST</span><span class="muted">taller = slower</span></div>
      <div class="bars">${bars || '<span class="muted">No finished map yet.</span>'}</div>
    </div>
    <div class="eg-block">
      <span class="d-label">TIME SPLIT</span>
      <div class="split-bar">${split.map((s) => s.pct ? `<div style="width:${s.pct}%;background:${s.color}"></div>` : "").join("")}</div>
      <div class="split-legend">${split.map((s) => `
        <div class="split-item"><span class="swatch" style="background:${s.color}"></span>
          <span class="split-name">${s.label}</span><span class="split-pct">${s.pct}%</span>
          <span class="muted">${dur(s.seconds)}</span></div>`).join("")}</div>
      ${league ? `<span class="muted">League: ${league}</span>` : ""}
    </div>
  </div>`;
}

function endgameSection() {
  const mappers = playerList().filter(inEndgame).sort(rankOrder());
  if (!mappers.length) return "";
  const rows = mappers.map((p) => {
    const eg = p.state?.endgame || {};
    const open = ui.expanded.has(p.name);
    const avg = eg.runs_total ? eg.map_time / eg.runs_total : null;
    const until = p.online ? Date.now() / 1000 + state.offset : p.state?.last_log_at;
    const hours = eg.first_map_at ? Math.max(0.1, (until - eg.first_map_at) / 3600) : null;
    return `
    <div class="eg-row ${p.online ? "" : "is-offline"}" style="--row-c:${p.color}">
      <div class="eg-grid">
        <div class="eg-who">${sigilSvg(p, 18)}<span style="color:${p.color}">${esc(p.name)}</span></div>
        <div class="eg-now">${nowCell(p)}</div>
        <span class="num strong">${eg.runs_total || 0}</span>
        <span class="num">${hours && eg.runs_total ? (eg.runs_total / hours).toFixed(1) : "—"}</span>
        <span class="num">${dur(avg)}</span>
        <span class="num strong">${eg.highest_tier ? "T" + eg.highest_tier : "—"}</span>
        <span class="num">${eg.map_deaths || 0}</span>
        <span class="num">${eg.boss_attempts || 0}</span>
        <button type="button" class="btn btn-small" aria-expanded="${open}" aria-controls="details-${esc(p.name)}"
          data-action="details" data-player="${esc(p.name)}" data-key="details:${esc(p.name)}">
          Details ${icon("chevron", 14, "currentColor", 2.2).replace("<svg", `<svg style="transform:${open ? "rotate(180deg)" : "none"}"`)}</button>
      </div>
      ${open ? details(p) : ""}
    </div>`;
  }).join("");
  return `
  <section aria-labelledby="h-endgame" class="panel">
    <div class="panel-head">
      <h2 id="h-endgame" class="d-h2">Endgame</h2>
      <span class="muted">${mappers.length} player${mappers.length > 1 ? "s" : ""} mapping</span>
    </div>
    <div class="scroll-x">
      <div class="eg-table">
        <div class="eg-grid eg-head d-label">
          <span>PLAYER</span><span>NOW</span><span class="num">MAPS</span><span class="num">MAPS/H</span>
          <span class="num">AVG MAP</span><span class="num">BEST</span><span class="num">DEATHS</span><span class="num">BOSSES</span><span></span>
        </div>
        ${rows}
      </div>
    </div>
  </section>`;
}

// ------------------------------------------------------------------ splits
function splitsSection() {
  const levels = ui.splits === "levels";
  const cols = levels ? (state.summary.level_cols || []) : actList();   // acts: when each was finished
  const data = (levels ? state.summary.levels : state.summary.acts) || {};
  const list = playerList().filter((p) => !otherGame(p)).sort(rankOrder());   // splits: the race's game only
  const head = cols.map((c) => `<span>${levels ? "L" + c : actShort(c)}</span>`).join("");
  const rows = list.map((p) => {
    const row = data[p.name] || {};
    const cells = cols.map((c) => {
      const v = row[String(c)];
      if (!v) return '<div class="split-cell is-empty"><span class="v">—</span></div>';
      const fastest = v.gap <= 0;
      return `<div class="split-cell ${fastest ? "is-fastest" : ""}"><span class="v">${splitText(v.t)}</span>
        <span class="sub">${gapText(v.gap)}</span></div>`;
    }).join("");
    return `<div class="split-row"><div class="eg-who">${sigilSvg(p, 18)}<span style="color:${p.color}">${esc(p.name)}</span></div>${cells}</div>`;
  }).join("");
  const toggle = (value, label) => `<button type="button" class="seg-btn" aria-pressed="${ui.splits === value}"
    data-action="splits" data-value="${value}" data-key="splits:${value}">${label}</button>`;
  return `
  <section aria-labelledby="h-splits" class="panel">
    <div class="panel-head">
      <h2 id="h-splits" class="d-h2">Splits</h2>
      <span class="muted">${ui.splits === "levels" ? "when each level was reached" : "when each act was finished"} · ${clockMode() === "personal" ? "own time from each character’s start" : "time from race start"} · gap to the fastest</span>
      <div class="d-spacer"></div>
      <div class="seg" role="group" aria-label="Split type">${toggle("acts", "Acts")}${toggle("levels", "Levels 70–100")}</div>
    </div>
    <div class="scroll-x">
      <div class="splits" style="--cols:${cols.length}">
        <div class="split-row split-head"><span></span>${head}</div>
        ${rows || '<p class="muted">No splits yet.</p>'}
      </div>
    </div>
  </section>`;
}

// ------------------------------------------------------------------ wiring
let wired = false;
function wire(root) {
  if (wired) return;
  wired = true;
  root.addEventListener("click", async (e) => {
    const el = e.target.closest("[data-action]");
    if (!el || !root.contains(el) || root.dataset.view !== "desktop") return;
    const a = el.dataset.action;
    if (a === "menu") return;                       // <details> toggles itself
    if (a === "events") ui.events = el.dataset.value;
    else if (a === "splits") ui.splits = el.dataset.value;
    else if (a === "details") {
      const n = el.dataset.player;
      ui.expanded.has(n) ? ui.expanded.delete(n) : ui.expanded.add(n);
    } else if (a === "pick") return openPicker(el.dataset.player, el);
    else if (a === "settings") return openSettings(el);
    else if (a.startsWith("race-")) {
      closeMenu(root);
      try {
        if (a === "race-start" && confirm("Start the race clock now? Splits from before now are ignored.")) await actions.race("start");
        if (a === "race-auto") await actions.race("auto");
        if (a === "race-reset" && confirm("Reset the race? This clears the clock, every split, the firsts and the event history. It can't be undone.")) await actions.race("reset_all");
      } catch (err) { alert(err.message); }
      return;
    } else return;
    render(root);
  });
  root.addEventListener("toggle", (e) => {
    if (e.target.matches?.("details.menu")) ui.menuOpen = e.target.open;
  }, true);
  document.addEventListener("click", (e) => {
    if (ui.menuOpen && !e.target.closest("details.menu")) closeMenu(root);
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && ui.menuOpen) closeMenu(root, true); });
}

function closeMenu(root, focusSummary = false) {
  const d = root.querySelector("details.menu");
  if (d) d.open = false;
  ui.menuOpen = false;
  if (focusSummary) d?.querySelector("summary")?.focus();
}

export function render(root) {
  if (root.dataset.view !== "desktop") {
    root.innerHTML = "";
    root.dataset.view = "desktop";
  }
  wire(root);
  const s = slots(root, ["header", "main"]);
  if (!s.main.classList.contains("d-main")) s.main.className = "d-main";
  const m = slots(s.main, ["players", "mid", "endgame", "splits"]);
  if (!m.mid.classList.contains("d-row")) m.mid.className = "d-row";
  const mid = slots(m.mid, ["race", "events"]);
  patch(s.header, header());
  patch(m.players, playersSection());
  patch(mid.race, raceSection());
  patch(mid.events, eventsSection());
  patch(m.endgame, endgameSection());
  patch(m.splits, splitsSection());
  refreshPicker();
}
