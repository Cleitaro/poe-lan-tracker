// "Character for <player>" dialog: which character from that player's game log the card
// follows. Automatic, one of the names seen in the log, or a typed name (pinned as soon
// as it shows up). The choice is sent to that player's agent through the hub.

import { state, actions } from "../store.js";
import { esc } from "../format.js";
import { sigilSvg } from "../sigils.js";
import { conflictOf, autoCandidate, joinNames } from "../model.js";
import { patch } from "./dom.js";
import { icon } from "./icons.js";

let dlg = null;
const cur = { player: null, choice: "auto", typed: "", error: "", busy: false, opener: null };

function ensureDialog() {
  if (dlg) return dlg;
  dlg = document.createElement("dialog");
  dlg.className = "dialog picker";
  dlg.setAttribute("aria-labelledby", "pk-title");
  document.body.appendChild(dlg);
  dlg.addEventListener("close", () => { cur.player = null; cur.opener?.focus?.(); });
  dlg.addEventListener("click", (e) => {
    if (e.target === dlg) return dlg.close();                    // click on the backdrop
    const a = e.target.closest("[data-action]")?.dataset.action;
    if (a === "close") dlg.close();
    if (a === "confirm") confirmChoice();
  });
  dlg.addEventListener("change", (e) => {
    if (e.target.name === "follow") { cur.choice = e.target.value; draw(); }
  });
  dlg.addEventListener("input", (e) => {
    if (e.target.id === "pk-name") {
      cur.typed = e.target.value;
      cur.choice = cur.typed.trim() ? "typed" : (cur.choice === "typed" ? "auto" : cur.choice);
      draw();
    }
  });
  dlg.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.id === "pk-name") { e.preventDefault(); confirmChoice(); }
  });
  return dlg;
}

function chosenName() {
  if (cur.choice === "auto") return null;
  if (cur.choice === "typed") return cur.typed.trim() || undefined;
  return cur.choice;
}

async function confirmChoice() {
  const name = chosenName();
  if (name === undefined || cur.busy) return;
  cur.busy = true; cur.error = ""; draw();
  try {
    await actions.setCharacter(cur.player, name);
    dlg.close();
  } catch (err) {
    cur.error = err.message || "Couldn't reach the hub.";
  } finally {
    cur.busy = false;
    if (dlg.open) draw();
  }
}

function body(p) {
  const st = p.state || {};
  const conflict = conflictOf(p);
  const manual = st.follow_mode === "manual";
  const autoNow = autoCandidate(p);
  const autoSeen = (st.seen || []).find((c) => c.name === autoNow);
  const onOtherCard = (name) => Object.values(state.players)
    .filter((q) => q.name !== p.name && q.state?.character === name).map((q) => q.name);

  let status = "";
  if (conflict?.kind === "same") {
    status = `<strong>${esc(conflict.character)} is on two cards</strong>
      <span>${esc(joinNames([p.name, ...conflict.with]))} follow the same character. Pick ${esc(p.name)}’s own character, or Automatic, so each card shows one player.</span>`;
  } else if (conflict?.kind === "unsure") {
    status = `<strong>Which one is ${esc(p.name)}’s character?</strong>
      <span>${esc(joinNames([p.name, ...conflict.with]))} have the same level-ups in their logs, so the tracker can’t tell them apart. Pick ${esc(p.name)}’s own character.</span>`;
  } else if (!conflict && manual) {
    // This card's pin leaves another card with nothing to follow.
    const victims = Object.values(state.players).filter((q) => {
      const c = q.name !== p.name ? conflictOf(q) : null;
      return c?.kind === "pinnedAway" && c.by === p.name;
    }).map((q) => q.name);
    if (victims.length) {
      status = `<strong>${esc(joinNames(victims))}’s card has nothing to follow</strong>
        <span>${esc(p.name)} is pinned to ${esc(st.character)}, a character that also appears in ${esc(joinNames(victims))}’s log. If it isn’t ${esc(p.name)}’s, pick ${esc(p.name)}’s own character or Automatic.</span>`;
    }
  } else if (conflict?.kind === "pinnedAway") {
    status = `<strong>${esc(conflict.by)}’s card is pinned to ${esc(conflict.character)}</strong>
      <span>That character also appears in ${esc(p.name)}’s log, so this card has nothing to follow. If ${esc(conflict.character)} is ${esc(p.name)}’s character, change ${esc(conflict.by)}’s card instead.</span>`;
  }

  const options = [{
    value: "auto", title: "Automatic", desc: "The character that levels most in this log",
    side: autoNow ? `now: ${autoNow}${autoSeen?.class ? " · " + autoSeen.class : ""}` : "nothing to follow yet",
    current: !manual,
  }];
  for (const c of st.seen || []) {
    const others = onOtherCard(c.name);
    options.push({
      value: c.name, title: c.name,
      desc: `${c.class || "class ?"} · level ${c.level} · ${c.recent} recent level-up${c.recent === 1 ? "" : "s"}`,
      side: others.length ? `Also on ${joinNames(others)}’s card` : c.excluded ? "Probably another PC’s" : "",
      warn: others.length > 0,
      current: manual && st.character === c.name,
    });
  }
  if (manual && st.character && !(st.seen || []).some((c) => c.name === st.character)) {
    options.push({ value: st.character, title: st.character, desc: "Pinned, not seen in this log yet", side: "", current: true });
  }

  const name = chosenName();
  const primary = cur.choice === "auto" ? "Follow automatically" : name ? `Follow ${name}` : "Follow…";
  return `
  <header class="dlg-head">
    ${sigilSvg(p, 28)}
    <div class="dlg-titles">
      <h2 id="pk-title" class="dlg-title">Character for <span style="color:${p.color}">${esc(p.name)}</span></h2>
      <span class="muted">Choose which character from ${esc(p.name)}’s game log this card follows.</span>
    </div>
    <button type="button" class="btn btn-icon btn-ghost" data-action="close" aria-label="Close">${icon("close", 18, "currentColor", 2.2)}</button>
  </header>
  <div class="dlg-body">
    ${status ? `<div class="notice" role="status">${icon("warn", 22, "var(--boss)")}<div>${status}</div></div>` : ""}
    <fieldset class="options">
      <legend class="d-label">FOLLOW</legend>
      ${options.map((o) => `
      <label class="option ${cur.choice === o.value ? "is-checked" : ""}">
        <input type="radio" name="follow" value="${esc(o.value)}" ${cur.choice === o.value ? "checked" : ""} data-key="opt:${esc(o.value)}">
        <span class="option-text">
          <span class="option-title">${esc(o.title)}${o.current ? '<span class="tag">CURRENT</span>' : ""}</span>
          <span class="muted">${esc(o.desc)}${o.side ? `<span class="option-side-inline ${o.warn ? "is-warn" : ""}"> · ${esc(o.side)}</span>` : ""}</span>
        </span>
        <span class="option-side ${o.warn ? "is-warn" : ""}">${o.warn ? icon("warn", 16) : ""}${esc(o.side)}</span>
      </label>`).join("")}
    </fieldset>
    <div class="field">
      <label for="pk-name" class="field-label">Or type a character name</label>
      <input id="pk-name" type="text" autocomplete="off" spellcheck="false" placeholder="Character name"
        value="${esc(cur.typed)}" data-key="pk-name">
      <span class="muted field-help">For a character that hasn’t shown up in this log yet. The card pins to it as soon as it appears.</span>
    </div>
    ${cur.error ? `<p class="form-error" role="alert">${esc(cur.error)}</p>` : ""}
    ${p.online ? "" : `<p class="form-error" role="alert">${esc(p.name)}’s agent is offline: the change can only be sent when it’s connected.</p>`}
  </div>
  <footer class="dlg-foot">
    <button type="button" class="btn btn-ghost" data-action="close">Cancel</button>
    <button type="button" class="btn btn-primary" data-action="confirm" data-key="pk-confirm"
      ${name === undefined || cur.busy || !p.online ? "disabled" : ""}>${esc(primary)}</button>
  </footer>`;
}

function draw() {
  const p = state.players[cur.player];
  if (!p) return dlg.close();
  patch(dlg, body(p));
}

export function openPicker(playerName, opener) {
  const p = state.players[playerName];
  if (!p) return;
  ensureDialog();
  const st = p.state || {};
  Object.assign(cur, { player: playerName, typed: "", error: "", busy: false, opener });
  if (st.follow_mode === "manual" && st.character) {
    const seen = (st.seen || []).some((c) => c.name === st.character);
    cur.choice = seen ? st.character : "typed";
    if (!seen) cur.typed = st.character;
  } else {
    cur.choice = "auto";
  }
  dlg._html = null;
  draw();
  dlg.showModal();
  dlg.querySelector('input[name="follow"]:checked')?.focus();
}

/** Called on every data update: keeps the open dialog's names and warnings current. */
export function refreshPicker() {
  if (dlg?.open && cur.player) draw();
}
