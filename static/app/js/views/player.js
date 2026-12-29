// One player's page (/player/<name>) — "Phone · Player detail" on the canvas.
// Same page on desktop (a centred column) and phone.

import { state, playerList, buildsOf } from "../store.js";
import { buildSwitch } from "./guide.js";
import { guideHref } from "../router.js";
import { esc, ordinal } from "../format.js";
import { live, playerClock } from "../live.js";
import { sigilSvg } from "../sigils.js";
import {
  phaseOf, placeOf, inEndgame, gapText, splitText, conflictOf, timeSplit, joinNames, clockMode, actList, actShort, endAct,
} from "../model.js";
import { patch } from "../ui/dom.js";
import { icon } from "../ui/icons.js";
import { openPicker, refreshPicker } from "../ui/picker.js";
import { openPlayerSounds } from "../ui/player-sounds.js";
import { endgameBlock, eventItem } from "./phone.js";


function nowMeta(p) {
  const st = p.state || {}, z = st.zone;
  if (!z) return "";
  const bits = [];
  if (z.area_level && z.act < endAct()) bits.push(`area level ${z.area_level}`);
  bits.push(`${live(z.entered_at)} in zone`);
  if (p.together?.length) bits.push(`partied with ${esc(joinNames(p.together))}`);
  return bits.join(" · ");
}

function tiles(p) {
  const lanes = state.summary.lanes || [];
  const lane = lanes.find((l) => l.name === p.name);
  let gapValue = "—", gapLabel = "gap to the fastest";
  if (lane?.pace?.campaign != null) {
    gapValue = lane.pace.gap > 0 ? gapText(lane.pace.gap) : "fastest";
    gapLabel = lane.pace.gap > 0 ? "behind at campaign end" : "campaign";
  } else if (lane?.pace?.act) {
    gapValue = lane.pace.gap > 0 ? gapText(lane.pace.gap) : "fastest";
    gapLabel = lane.pace.gap > 0 ? `behind after Act ${lane.pace.act}` : `on Act ${lane.pace.act}`;
  }
  return `
  <div class="p-tiles">
    <div class="p-tile"><b>${lane ? ordinal(lane.rank) : "—"}</b><span>race position</span></div>
    <div class="p-tile"><b>${esc(gapValue)}</b><span>${esc(gapLabel)}</span></div>
    <div class="p-tile"><b>${icon("skull", 18, "var(--danger)", 2.2)}${p.state?.deaths ?? 0}</b><span>deaths</span></div>
  </div>`;
}

function splitList(rows, keys, label) {
  return `<ol class="p-splits">${keys.map((k) => {
    const v = rows[String(k)];
    return `<li><span class="p-split-key">${label(k)}</span>
      <span class="p-split-time ${v ? (v.gap <= 0 ? "is-fastest" : "") : "is-empty"}">${v ? splitText(v.t) : "—"}</span>
      <span class="p-split-gap">${v ? gapText(v.gap) : ""}</span></li>`;
  }).join("")}</ol>`;
}

function body(p) {
  const st = p.state || {}, phase = phaseOf(p);
  const conflict = conflictOf(p);
  const own = Object.keys(state.playerSounds[p.name] || {}).length;
  const manual = st.follow_mode === "manual";
  const acts = state.summary.acts?.[p.name] || {};
  const levels = state.summary.levels?.[p.name] || {};
  const levelCols = state.summary.level_cols || [];
  const anyLevel = levelCols.some((l) => levels[String(l)]);
  const split = inEndgame(p) ? timeSplit(p) : null;
  const events = state.events.filter((e) => (e.players || [e.player]).includes(p.name) && e.kind !== "zone").slice(-8).reverse();
  return `
  <header class="p-top">
    <a class="p-back" data-link href="/">${icon("chevron", 20, "currentColor", 2.2).replace("<svg", '<svg style="transform:rotate(90deg)"')}Players</a>
    <div class="grow"></div>
    <a class="p-guide" data-link href="${guideHref(p.name)}">${icon("book", 18)} Leveling guide</a>
    ${buildsOf(p.name).length > 1 ? buildSwitch(p.name) : ""}
    <span class="p-race">${state.race.effective_start ? live(state.race.effective_start) : ""}</span>
    <sound-control></sound-control>
  </header>
  <section class="p-head">
    ${sigilSvg(p, 40)}
    <div class="p-head-text">
      <h1 class="p-name">${esc(p.name)}</h1>
      <span class="p-sub">${esc(st.class || "—")}${p.together?.length ? `<span class="p-party">${icon("link", 16)} with ${esc(joinNames(p.together))}</span>` : ""}${p.online ? "" : '<span class="tag-offline">offline</span>'}</span>
    </div>
    <div class="p-level-box"><span class="d-label">LEVEL</span><span class="p-level">${st.character ? st.level : "—"}</span></div>
  </section>

  <section class="p-box ${conflict ? "is-conflict" : ""}" aria-labelledby="pp-char">
    <h2 id="pp-char" class="d-label">FOLLOWED CHARACTER</h2>
    <div class="p-char-row">
      <div class="grow p-char-text">
        <b>${st.character ? `${esc(st.character)}${st.class ? " · " + esc(st.class) : ""}${st.character ? `, level ${st.level}` : ""}` : "Waiting for a level-up"}</b>
        <span class="muted small">${manual ? "Pinned from the dashboard" : "Auto: the character that levels most in this log"}</span>
      </div>
      <button type="button" class="btn" aria-haspopup="dialog" data-action="p-pick" data-key="p-pick">Change</button>
    </div>
    ${conflict ? `<div class="card-warn">${icon("warn", 18)}<span>${conflict.kind === "same"
      ? `Same character as ${esc(joinNames(conflict.with))}’s card`
      : `${esc(conflict.by)}’s card is pinned to ${esc(conflict.character)}, from this log`}</span></div>` : ""}
  </section>

  <section class="p-box" aria-labelledby="pp-snd">
    <h2 id="pp-snd" class="d-label">SOUNDS</h2>
    <div class="p-char-row">
      <div class="grow p-char-text">
        <b>${own ? `${own} of their own` : "Same as everyone"}</b>
        <span class="muted small">What every screen plays when ${esc(p.name)} dies, levels up, starts a boss fight…</span>
      </div>
      <button type="button" class="btn" aria-haspopup="dialog" data-action="p-sounds" data-key="p-sounds">Change</button>
    </div>
  </section>

  <section class="p-section" aria-labelledby="pp-now">
    <h2 id="pp-now" class="p-h2">Now</h2>
    <div class="p-now">
      <div class="card-where"><span class="phase phase-${phase.kind}">${esc(phase.label)}</span><span class="p-zone">${esc(placeOf(p))}</span></div>
      <span class="muted small">${nowMeta(p)}</span>
      ${clockMode() === "personal" ? `<span class="p-own">${icon("clock", 16)} Their time <b>${playerClock(p)}</b></span>` : ""}
    </div>
    ${tiles(p)}
  </section>

  ${inEndgame(p) ? `
  <section class="p-section" aria-labelledby="pp-eg">
    <h2 id="pp-eg" class="p-h2">Endgame</h2>
    <div class="p-eg">${endgameBlock(p)}</div>
    <div class="p-split-bar">${split.map((s) => s.pct ? `<div style="width:${s.pct}%;background:${s.color}"></div>` : "").join("")}</div>
    <div class="p-split-legend">${split.map((s) => `<span><i style="background:${s.color}"></i>${s.label} <b>${s.pct}%</b></span>`).join("")}</div>
  </section>` : ""}

  <section class="p-section" aria-labelledby="pp-splits">
    <div class="p-section-head"><h2 id="pp-splits" class="p-h2">Act splits</h2><span class="muted small">when each act was finished · ${clockMode() === "personal" ? "own time · " : ""}gap to the fastest</span></div>
    ${splitList(acts, actList(), (k) => actShort(k))}
  </section>

  <section class="p-section" aria-labelledby="pp-lvl">
    <h2 id="pp-lvl" class="p-h2">Level splits</h2>
    ${anyLevel ? splitList(levels, levelCols, (k) => "L" + k)
      : `<p class="muted small">Level splits start at level 70. ${esc(p.name)} is level ${st.level ?? "—"}.</p>`}
  </section>

  ${events.length ? `
  <section class="p-section" aria-labelledby="pp-ev">
    <h2 id="pp-ev" class="p-h2">Recent events</h2>
    <ol class="m-events">${events.map(eventItem).join("")}</ol>
  </section>` : ""}`;
}

let wired = false;
export function render(root, route) {
  if (root.dataset.view !== "player") {
    root.innerHTML = '<main class="p-page"></main>';
    root.dataset.view = "player";
  }
  if (!wired) {
    wired = true;
    root.addEventListener("click", (e) => {
      const b = e.target.closest('[data-action="p-pick"], [data-action="p-sounds"]');
      if (!b || root.dataset.view !== "player") return;
      const open = b.dataset.action === "p-pick" ? openPicker : openPlayerSounds;
      open(decodeURIComponent(location.pathname.split("/").pop()), b);
    });
  }
  const main = root.querySelector(".p-page");
  const p = state.players[route.name];
  if (!p) {
    patch(main, `<a class="p-back" data-link href="/">‹ Players</a>
      <p class="muted">${state.connected ? `No player called “${esc(route.name)}”.` : "Connecting…"}</p>
      ${playerList().length ? `<ul class="p-others">${playerList().map((q) => `<li><a data-link href="/player/${encodeURIComponent(q.name)}">${esc(q.name)}</a></li>`).join("")}</ul>` : ""}`);
    return;
  }
  main.style.setProperty("--c", p.color);
  patch(main, body(p));
  refreshPicker();
}
