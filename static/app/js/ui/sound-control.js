// <sound-control>: the speaker button in the page headers, and its small panel (switch,
// volume and whose events). An element of its own, so it keeps working when a header is redrawn, whichever
// view draws it. Its parts are updated in place: a click or a drag is never cut short.

import { screenSound, onScreenSound } from "../screen-sound.js";
import { play, setPrefs } from "../audio.js";
import { icon } from "./icons.js";
import { esc } from "../format.js";

let open = false;          // survives a redraw of the header
const BLIP = { key: "volume", src: "/static/sounds/blip.wav", max_sec: 1 };
const blip = () => play({ ...BLIP, vol: screenSound().volume }, { force: true });

function note(s) {
  if (s.quiet) return "Quiet mode is on in the TV & race settings: no sound on any screen.";
  if (!s.on) return "You hear the race events, like on the TV. Saved in this browser only.";
  if (s.locked) return "Click anywhere on the page to enable sound: browsers keep a page silent until then.";
  if (s.elsewhere === "tv") return "The TV view open in this browser plays the sounds.";
  if (s.elsewhere === "tab") return "Another tab of this browser plays the sounds, so you hear them once.";
  return matchMedia("(pointer: coarse)").matches ? "Works while this page is open and the screen is on." : "Keep this page open: it plays in the background too.";
}

class SoundControl extends HTMLElement {
  connectedCallback() {
    this.innerHTML = `
      <button type="button" class="btn btn-icon ss-btn" data-key="here:btn" aria-haspopup="dialog"><span class="ss-icon"></span><span class="ss-text">Click to enable sound</span></button>
      <div class="ss-pop" role="dialog" aria-label="Sound on this screen">
        <label class="ss-row"><input type="checkbox" data-key="here:on"><b>Play sounds on this screen</b></label>
        <label class="ss-row"><span>Volume</span><input type="range" min="0" max="100" step="5" data-key="here:vol" aria-label="Volume on this screen"><span class="ss-pct"></span></label>
        <label class="ss-row"><span>Whose events</span><select data-key="here:who"></select></label>
        <p class="muted small ss-note" role="status"></p>
      </div>`;
    const $ = (q) => this.querySelector(q);
    this.el = { btn: $(".ss-btn"), icon: $(".ss-icon"), pop: $(".ss-pop"), on: $('[type="checkbox"]'), vol: $('[type="range"]'), pct: $(".ss-pct"), note: $(".ss-note"), who: $("select") };
    this.el.btn.addEventListener("click", () => { open = !open; this.sync(); });
    this.el.on.addEventListener("change", (e) => { setPrefs({ muted: !e.target.checked }); if (e.target.checked) blip(); });
    this.el.vol.addEventListener("input", (e) => setPrefs({ volume: Number(e.target.value) / 100 }));
    this.el.vol.addEventListener("change", blip);
    this.el.who.addEventListener("change", (e) => setPrefs({ who: e.target.value }));
    this.off = onScreenSound(() => this.sync());
    this.sync();
  }

  disconnectedCallback() { this.off?.(); }

  sync() {
    const s = screenSound(), e = this.el, locked = s.on && s.locked && !s.quiet, silent = !s.on || s.quiet;
    if (e.shown !== silent) { e.shown = silent; e.icon.innerHTML = icon(silent ? "speaker-off" : "speaker", 20); }
    e.btn.classList.toggle("is-on", !silent);
    e.btn.classList.toggle("is-locked", locked);
    e.btn.setAttribute("aria-expanded", String(open));
    e.btn.setAttribute("aria-label", `Sound on this screen: ${s.quiet ? "quiet mode" : !s.on ? "off" : locked ? "click to enable" : "on"}`);
    e.btn.title = e.btn.getAttribute("aria-label");
    e.pop.hidden = !open;
    e.on.checked = s.on;
    e.vol.disabled = !s.on;
    if (Number(e.vol.value) !== Math.round(s.volume * 100)) e.vol.value = Math.round(s.volume * 100);
    e.pct.textContent = `${Math.round(s.volume * 100)}%`;
    const names = s.who && !s.players.includes(s.who) ? [...s.players, s.who] : s.players;
    const list = `<option value="">Everyone</option>${names.map((n) => `<option value="${esc(n)}">Only ${esc(n)}</option>`).join("")}`;
    if (e.list !== list) { e.list = list; e.who.innerHTML = list; }
    if (e.who.value !== s.who) e.who.value = s.who;
    e.who.disabled = !s.on;
    const text = note(s);
    if (e.note.textContent !== text) e.note.textContent = text;
  }
}
customElements.define("sound-control", SoundControl);

const close = () => { open = false; for (const el of document.querySelectorAll("sound-control")) el.sync(); };
document.addEventListener("click", (e) => { if (open && !e.target.closest?.("sound-control")) close(); });
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape" || !open) return;
  e.stopPropagation();               // only closes the panel (the guide uses Escape too)
  close();
  document.querySelector("sound-control .ss-btn")?.focus();
}, true);
