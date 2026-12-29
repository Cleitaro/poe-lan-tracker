// Redraw only what changed, without losing keyboard focus.
//
// Each section of a page is rendered to an HTML string. patch() swaps the section's
// content only when that string changed, so hovering, scrolling and focus in the other
// sections are untouched. Timers are left empty in the HTML (filled by tickLive), so a
// ticking clock never counts as a change.

import { tickLive } from "../live.js";

/** Replace `el`'s content with `html` if it changed. Keeps focus on the element with the same data-key. */
export function patch(el, html) {
  if (!el || el._html === html) return false;
  const active = document.activeElement;
  const key = active && el.contains(active) ? active.dataset.key : null;
  const caret = key && "selectionStart" in active ? active.selectionStart : null;
  el.innerHTML = html;
  el._html = html;
  tickLive(el);
  if (key) {
    const again = el.querySelector(`[data-key="${CSS.escape(key)}"]`);
    if (again) {
      again.focus({ preventScroll: true });
      if (caret != null && "setSelectionRange" in again) {
        try { again.setSelectionRange(caret, caret); } catch { /* not a text field */ }
      }
    }
  }
  return true;
}

/** patch() for a dialog redrawn as a whole: its scrolled part (.dlg-body) stays where it was. */
export function patchDialog(dlg, html) {
  const top = dlg.querySelector(".dlg-body")?.scrollTop || 0;
  if (!patch(dlg, html)) return false;
  const body = dlg.querySelector(".dlg-body");
  if (body) body.scrollTop = top;
  return true;
}

/** Make sure `root` contains one element per name (in order) and return them by name. */
export function slots(root, names, tag = "div") {
  const out = {};
  for (const name of names) {
    let el = root.querySelector(`:scope > [data-slot="${name}"]`);
    if (!el) {
      el = document.createElement(tag);
      el.dataset.slot = name;
      root.appendChild(el);
    }
    out[name] = el;
  }
  return out;
}
