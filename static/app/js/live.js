// Ticking timers without redrawing the page: views print <span data-live …> elements,
// and one 1-second timer updates only their text.
//
// The HTML holds no time text, so a section's HTML doesn't change every second (see
// ui/dom.js); tickLive() fills the text right after each render and then every second.

import { now, state } from "./store.js";
import { dur } from "./format.js";
import { personalClock } from "./model.js";

/**
 * A timer that keeps counting: `base` seconds already elapsed plus the time since `from`
 * (hub epoch seconds; omit `from` for a frozen value).
 */
export function live(from, base = 0, prefix = "") {
  if (!from) return `<span>${prefix}${dur(base || 0)}</span>`;
  return `<span data-live data-from="${from}" data-base="${base || 0}" data-prefix="${prefix}"></span>`;
}

/** A player's own clock (per-player race clock). Shows "paused" while they're away. */
export function playerClock(p) {
  return `<span class="pclock" data-pclock="${encodeURIComponent(p.name)}"></span>`;
}

export function tickLive(root = document) {
  for (const el of root.querySelectorAll("[data-live]")) {
    const from = parseFloat(el.dataset.from);
    if (!from) continue;
    const text = el.dataset.prefix + dur((parseFloat(el.dataset.base) || 0) + now() - from);
    if (el.textContent !== text) el.textContent = text;
  }
  for (const el of root.querySelectorAll("[data-pclock]")) {
    const p = state.players[decodeURIComponent(el.dataset.pclock)];
    const c = personalClock(p);
    const text = c.known ? dur(c.seconds) : "—";
    if (el.textContent !== text) el.textContent = text;
    el.classList.toggle("is-paused", c.paused);
    el.title = c.known ? (c.paused ? "Paused: away (game closed, AFK or no activity)" : "Their own time") : "Starts when a new character enters the first zone";
  }
}
