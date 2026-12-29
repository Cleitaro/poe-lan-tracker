// What the settings' Sounds tab and a player's Sounds window share: the library, the list
// of sounds to choose from, and uploading.

import { state, actions } from "../store.js";
import { esc } from "../format.js";
import { measure } from "../audio.js";

const MAX_FILE = 2 * 1024 * 1024;
// What the voice says in a preview (the real line names the player and the act/boss/map).
export const SAMPLE = {
  act_first: "Kolby finished act 3 first", act_record: "Kolby set a new record on act 3",
  act_together: "Kolby and Mira finished act 3 together", act_done: "Kolby finished act 3",
  campaign_win: "Kolby finished the campaign first!", campaign_done: "Kolby finished the campaign, place 2",
  level_milestone: "Kolby is now level 90", level_any: "Kolby is now level 12",
  death_boss: "Kolby died fighting The Maven", death_map: "Kolby died in a tier 16 map", death: "Kolby died",
  boss_uber: "Kolby is fighting Uber Sirus", boss_start: "Kolby is fighting Sirus",
  map_start: "Kolby entered Crimson Temple, tier 16", new_char: "Kolby started a new character",
  player_join: "Kolby joined", player_leave: "Kolby left", race_start: "The race has started",
};

export const durations = new Map();   // sound url -> seconds (measured by the browser), null = unknown
export const lib = () => state.library || { builtin: [], files: [], events: [], total: 0, skipped: [], limits: {} };
export const soundById = (id) => [...lib().builtin, ...lib().files].find((x) => x.id === id);
export const maxSeconds = () => lib().limits.seconds || 10;

/** <option>s of a sound list. first: the ones before the library, instead of "None". */
export function soundOptions(selected, first = null) {
  const L = lib();
  const opt = (x) => `<option value="${esc(x.id)}" ${x.id === selected ? "selected" : ""}>${esc(x.name)}</option>`;
  const missing = selected && !first && !soundById(selected) ? `<option value="${esc(selected)}" selected>(missing sound)</option>` : "";
  return `${first ?? `<option value="" ${selected ? "" : "selected"}>— None —</option>`}${missing}
    <optgroup label="Built-in">${L.builtin.map(opt).join("")}</optgroup>
    ${L.files.length ? `<optgroup label="Your sounds">${L.files.map(opt).join("")}</optgroup>` : ""}
    <option value="__upload">Upload new…</option>`;
}

/** The catalogue in its groups, as HTML. row(ev): one event's row. */
export function eventGroups(events, row) {
  const groups = new Map();
  for (const ev of events) groups.set(ev.group, (groups.get(ev.group) || "") + row(ev));
  return [...groups].map(([name, rows]) => `<div class="snd-group"><div class="snd-group-name">${esc(name)}</div>${rows}</div>`).join("");
}

/** Upload files to the library. chosen(id): given when they are for one event.
 *  Returns what happened, for the user. */
export async function uploadSounds(files, chosen = null) {
  const notes = [];
  for (const f of files) {
    if (f.size > MAX_FILE) { notes.push(`${f.name}: bigger than 2 MB, not uploaded.`); continue; }
    try {
      const url = URL.createObjectURL(f);
      const d = await measure(url);
      URL.revokeObjectURL(url);
      const id = await actions.uploadSound(f);
      const x = soundById(id);
      if (x) durations.set(x.url, d);
      chosen?.(id);
      notes.push(`${f.name}: added${d != null && d > maxSeconds() ? ` (${Math.round(d)} s long: it will be cut at ${maxSeconds()} s)` : ""}${chosen ? " and chosen. Click Save to keep the choice." : "."}`);
    } catch (err) {
      notes.push(err.message || `${f.name}: couldn’t reach the hub.`);
    }
  }
  return notes.join(" ");
}

/** A hidden file input for sounds. picked(files) is called when the user chose some. */
export function soundFileInput(multiple, picked) {
  const el = document.createElement("input");
  Object.assign(el, { type: "file", accept: ".mp3,.wav,.m4a,.ogg,audio/*", multiple, hidden: true });
  document.body.appendChild(el);
  el.addEventListener("change", () => { const files = [...el.files]; el.value = ""; if (files.length) picked(files); });
  return el;
}
