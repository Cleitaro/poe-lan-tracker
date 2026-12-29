// Leveling guide viewer (/guide/<player>): the pictures for the act the player's character
// has reached, switching by itself when they reach the next act. For a second monitor or
// a phone next to the game.
//
// The act followed is the furthest act reached (so a quick trip back to an earlier town
// doesn't flip the page). An act with no page shows the last act before it that has one.
// ◀ ▶ (or the arrow keys) look at other acts; the page goes back to following when you
// click "Back to Act N" or when the player reaches a new act.

import { state, playerList, guideFor, buildsOf, actions } from "../store.js";
import { esc } from "../format.js";
import { sigilSvg } from "../sigils.js";
import { characterLine, gameProfile } from "../model.js";
import { navigate, guideHref, guideEditHref } from "../router.js";
import { patch, slots } from "../ui/dom.js";
import { icon } from "../ui/icons.js";

const LS_KEY = "poe-guide-player";
// The acts of the game the guide is written for (PoE 1: 10, PoE 2: 6).
let gp = null;
const acts = () => Array.from({ length: gp?.acts || 10 }, (_, i) => i + 1);
const name = (a) => gp?.labels?.[a] || `Act ${a}`;
const button = (a) => { const s = gp?.shorts?.[a]; return s && !/^A\d/.test(s) ? s : String(a); };

const ui = { name: null, viewing: null, followed: null, zoom: null };

/** The act the guide follows: {act, done} (done = campaign finished), act null if unknown. */
export function guideAct(p) {
  const st = p?.state || {};
  const reached = Object.keys(st.act_reached || {}).map(Number).filter((a) => a >= 1);
  const g = gameProfile(st.game || "poe1");
  if (reached.includes(g.end)) return { act: g.acts, done: true };
  const best = reached.length ? Math.max(...reached) : (st.zone?.act >= 1 && st.zone.act < g.end ? st.zone.act : null);
  return { act: best, done: false };
}

const pagesOf = (build) => build?.acts || {};

/**
 * Which build a player follows: a menu when they have several (changes it on every
 * screen), else the build's name. Used here and on the player page.
 */
export function buildSwitch(player) {
  const mine = buildsOf(player), on = guideFor(player);
  if (mine.length < 2) return on ? `<span class="g-build-name small">${esc(on.name)}</span>` : "";
  return `<select class="g-build-pick" data-guide-pick="${esc(player)}" data-key="gpick:${esc(player)}" aria-label="Build ${esc(player)} follows">
    ${mine.map((b) => `<option value="${esc(b.id)}" ${b.id === on?.id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select>`;
}
document.addEventListener("change", (e) => {
  const sel = e.target.closest?.("[data-guide-pick]");
  if (sel) actions.followGuide(sel.dataset.guidePick, sel.value).catch((err) => console.error(err));
});
const pageAtOrBefore = (build, act) => {
  for (let a = act; a >= 1; a--) if (pagesOf(build)[a]?.length) return a;
  return null;
};

// ------------------------------------------------------------------ choose a player
function chooser() {
  const names = new Set(playerList().map((p) => p.name));
  for (const b of state.guides.builds) names.add(b.owner);
  const rows = [...names].map((n) => {
    const p = state.players[n], b = guideFor(n);
    const pages = b ? Object.keys(b.acts).length : 0, n2 = buildsOf(n).length;
    return `<li><a data-link class="g-choice" href="${guideHref(n)}" data-pick="${esc(n)}">
      ${p ? sigilSvg(p, 22) : icon("book", 20)}
      <span class="g-choice-name">${esc(n)}</span>
      <span class="muted small">${n2 > 1 ? `${esc(b.name)} · ` : ""}${pages ? `${pages} act page${pages > 1 ? "s" : ""}` : "no guide yet"}${p && !p.online ? " · offline" : ""}</span>
      ${icon("arrow-right", 18)}</a></li>`;
  }).join("");
  return `
  <div class="g-choose">
    <sound-control></sound-control>
    <h1 class="display">Leveling guide</h1>
    <p class="muted">Whose guide should this screen follow? This browser remembers it.</p>
    ${rows ? `<ul class="g-choices">${rows}</ul>` : `<p class="muted">No players yet. Start an agent, or <a data-link href="${guideEditHref()}">make a guide</a> first.</p>`}
    <p><a data-link href="${guideEditHref()}">${icon("edit", 16)} Edit the guides</a> · <a data-link href="/">Dashboard</a></p>
  </div>`;
}

// ------------------------------------------------------------------ the guide
function head(p, build, cur, shown) {
  const pages = pagesOf(build);
  const actBtn = (a) => {
    const cls = [pages[a]?.length ? "has-page" : "", a === cur.act ? "is-current" : "", a === shown ? "is-shown" : ""].join(" ");
    return `<button type="button" class="g-act ${cls}" data-act="${a}" data-key="act:${a}"
      aria-label="${esc(name(a))}${a === cur.act ? " (current)" : ""}${pages[a]?.length ? "" : ", no page"}" ${a === shown ? 'aria-current="page"' : ""}>${esc(button(a))}</button>`;
  };
  const st = p?.state || {};
  return `
  <header class="g-head">
    <div class="g-who">
      ${p ? sigilSvg(p, 26) : icon("book", 24)}
      <div><h1 class="g-name">${esc(ui.name)}</h1>
        <span class="muted small">${p ? esc(characterLine(p)) : "not connected"}${p && st.character ? ` · level ${st.level}` : ""}${p && !p.online ? " · offline" : ""}</span></div>
      ${buildSwitch(ui.name)}
    </div>
    <nav class="g-acts" aria-label="Acts">
      <button type="button" class="btn btn-icon btn-ghost" data-nav="-1" data-key="nav:-1" aria-label="Previous act" ${shown <= 1 ? "disabled" : ""}>${icon("arrow-left", 20)}</button>
      ${acts().map(actBtn).join("")}
      <button type="button" class="btn btn-icon btn-ghost" data-nav="1" data-key="nav:1" aria-label="Next act" ${shown >= acts().length ? "disabled" : ""}>${icon("arrow-right", 20)}</button>
    </nav>
    <div class="g-links">
      <a class="btn btn-ghost" data-link href="${guideEditHref(ui.name)}">${icon("edit", 16)} Edit</a>
      <a class="btn btn-ghost" data-link href="/guide" data-action="change">Change player</a>
      <sound-control></sound-control>
    </div>
  </header>`;
}

function status(cur, shown, page) {
  const back = cur.act && shown !== cur.act
    ? ` <button type="button" class="btn g-back-btn" data-action="follow" data-key="follow">Back to ${esc(name(cur.act))}</button>` : "";
  let text;
  if (!cur.act) text = "Waiting for the character to enter Act 1.";
  else if (ui.viewing != null && shown !== cur.act) text = `Looking at ${esc(name(shown))}.`;
  else text = cur.done ? `Campaign done. Showing the ${esc(name(acts().length))} page.` : `${esc(name(cur.act))}: following ${esc(ui.name)}.`;
  if (shown && page && page !== shown) text += ` No page for ${esc(name(shown))}: showing ${esc(name(page))}.`;
  return `<p class="g-status" role="status">${icon(ui.viewing != null ? "book" : "pin", 16)} ${text}${back}</p>`;
}

function pictures(build, page, shown) {
  if (!page) {
    return `<div class="g-empty"><p>No page for ${esc(name(shown || 1))}${shown > 1 ? " or before" : ""} yet.</p>
      <a class="btn btn-primary" data-link href="${guideEditHref(ui.name)}">${icon("edit", 16)} Make one</a></div>`;
  }
  const pics = pagesOf(build)[page];
  return `
  <div class="g-act-title display">${esc(name(page))}</div>
  <div class="g-pics n-${Math.min(pics.length, 4)}">
    ${pics.map((x, i) => `
      <figure class="g-pic">
        ${x.caption ? `<figcaption>${esc(x.caption)}</figcaption>` : ""}
        <button type="button" class="g-pic-btn" data-zoom="${i}" data-key="zoom:${i}" aria-label="Zoom ${esc(x.caption || `picture ${i + 1}`)}">
          <img src="/guides/img/${esc(x.img)}" alt="${esc(x.caption || `Act ${page}, picture ${i + 1}`)}" decoding="async"></button>
      </figure>`).join("")}
  </div>`;
}

function zoomLayer(build, page) {
  const x = ui.zoom != null && pagesOf(build)[page]?.[ui.zoom];
  if (!x) return "";
  return `<div class="g-zoom" data-action="unzoom" role="dialog" aria-label="${esc(x.caption || "Picture")}">
    ${x.caption ? `<div class="g-zoom-cap">${esc(x.caption)}</div>` : ""}
    <img src="/guides/img/${esc(x.img)}" alt="${esc(x.caption || "")}">
    <span class="g-zoom-hint muted small">Click or press Esc to close</span></div>`;
}

let wired = false;
function wire(root) {
  if (wired) return;
  wired = true;
  root.addEventListener("click", (e) => {
    if (root.dataset.view !== "guide") return;
    const t = e.target;
    const pick = t.closest("[data-pick]");
    if (pick) { try { localStorage.setItem(LS_KEY, pick.dataset.pick); } catch { /* ignore */ } return; }
    if (t.closest('[data-action="change"]')) { try { localStorage.removeItem(LS_KEY); } catch { /* ignore */ } return; }
    const act = t.closest("[data-act]");
    if (act) { show(Number(act.dataset.act)); return; }
    const nav = t.closest("[data-nav]");
    if (nav) { show((ui.shown || 1) + Number(nav.dataset.nav)); return; }
    if (t.closest('[data-action="follow"]')) { ui.viewing = null; render(root, { name: ui.name }); return; }
    const z = t.closest("[data-zoom]");
    if (z) { ui.zoom = Number(z.dataset.zoom); render(root, { name: ui.name }); return; }
    if (t.closest('[data-action="unzoom"]')) { ui.zoom = null; render(root, { name: ui.name }); }
  });
  addEventListener("keydown", (e) => {
    if (root.dataset.view !== "guide" || !ui.name || e.target.closest?.("input, textarea, select")) return;
    if (e.key === "Escape") {
      if (ui.zoom != null) ui.zoom = null; else ui.viewing = null;
      render(root, { name: ui.name });
    } else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      show((ui.shown || 1) + (e.key === "ArrowLeft" ? -1 : 1));
    }
  });
  function show(a) {
    ui.viewing = Math.max(1, Math.min(acts().length, a));
    ui.zoom = null;
    render(root, { name: ui.name });
  }
}

export function render(root, route) {
  if (root.dataset.view !== "guide") {
    root.dataset.view = "guide";
    root.innerHTML = "";
  }
  wire(root);
  if (!route.name) {
    let saved = null;
    try { saved = localStorage.getItem(LS_KEY); } catch { /* ignore */ }
    if (saved && (state.players[saved] || guideFor(saved))) { navigate(guideHref(saved), { replace: true }); return; }
    ui.name = null;
    const { body } = slots(root, ["body"]);
    patch(body, chooser());
    return;
  }
  if (ui.name !== route.name) Object.assign(ui, { name: route.name, viewing: null, followed: null, zoom: null });
  try { localStorage.setItem(LS_KEY, route.name); } catch { /* ignore */ }
  const p = state.players[route.name], build = guideFor(route.name);
  gp = gameProfile(build?.game || p?.state?.game || state.game.id);
  const cur = p ? guideAct(p) : { act: null, done: false };
  if (cur.act !== ui.followed) { ui.followed = cur.act; ui.viewing = null; ui.zoom = null; }   // new act: follow again
  const shown = ui.viewing ?? cur.act ?? 1;
  ui.shown = shown;
  const page = pageAtOrBefore(build, shown);
  const { body } = slots(root, ["body"]);
  patch(body, `<div class="g-page">${head(p, build, cur, shown)}${status(cur, shown, page)}
    <main class="g-main">${pictures(build, page, shown)}</main>${zoomLayer(build, page)}</div>`);
}
