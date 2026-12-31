// Facts derived from a player's raw state, shared by every view so all screens agree.

import { state, now } from "./store.js";

// ------------------------------------------------------------------ the race's game
/** Act numbers of the campaign: [1..10] in PoE 1, [1..6] in PoE 2. */
export const actList = () => Array.from({ length: state.game.acts }, (_, i) => i + 1);
/** The "act" number that means the endgame (PoE 1: 11). */
export const endAct = () => state.game.end;
/** "Act 4", "Interludes" … */
export const actLabel = (a) => state.game.labels?.[a] || `Act ${a}`;
/** "A4", "INT" … */
export const actShort = (a) => (a === state.game.end ? "END" : state.game.shorts?.[a] || `A${a}`);
/** Is this player's agent reading another game than the race? (shown, not raced) */
export const otherGame = (p) => !!p?.state && (p.state.game || "poe1") !== state.game.id;
/** Profile of a game by id (acts, labels): for guides written for another game than the race. */
export const gameProfile = (id) => state.games.find((g) => g.id === id) || state.game;
/** "PoE 2" — short game name for tags. */
export const gameShort = (id) => (id === "poe2" ? "PoE 2" : "PoE 1");

/** The world map page only knows Path of Exile 2. */
export const hasWorldMap = () => state.game.id === "poe2";

/** Short badge for where the player is: ACT 7, T14, BOSS, DELVE, HIDEOUT… */
export function phaseOf(p) {
  const z = p?.state?.zone;
  if (!z) return { label: "—", kind: "none" };
  switch (z.kind) {
    case "map": return { label: z.tier ? `T${z.tier}` : "MAP", kind: "map" };
    case "boss": return { label: "BOSS", kind: "boss" };
    case "league": return { label: (z.label || "LEAGUE").toUpperCase(), kind: "league" };
    case "hideout": return { label: "HIDEOUT", kind: "hideout" };
    case "lab": return { label: "LAB", kind: "league" };
    case "subarea": return { label: z.act === endAct() || !z.act ? "SIDE AREA" : actLabel(z.act).toUpperCase(), kind: "map" };
    default:
      if (z.act >= 1 && z.act < endAct()) return { label: actLabel(z.act).toUpperCase(), kind: z.town ? "town" : "campaign" };
      if (z.act === endAct()) return { label: "ENDGAME", kind: "town" };
      return { label: "—", kind: "other" };
  }
}

/** Main line under the badge: zone name, or the boss's name in a boss fight. */
export function placeOf(p) {
  const z = p?.state?.zone;
  if (!z) return "Waiting for the game…";
  if (z.kind === "boss") return z.label || z.name;
  return z.name;
}

/** Is this player past the campaign? */
export function inEndgame(p) {
  const st = p?.state || {}, eg = st.endgame || {};
  return !!(st.act_reached?.[String(endAct())] || eg.runs_total || eg.current);
}

/** "Kolby · Witch", or a hint while the agent hasn't picked a character yet. */
export function characterLine(p) {
  const st = p?.state || {};
  if (!st.character) return "Waiting for a level-up";
  return st.class ? `${st.character} · ${st.class}` : st.character;
}

/** Time in the current map/boss run so far (seconds), or null. */
export function runTime(run) {
  if (!run) return null;
  return (run.time_in || 0) + (run.stint_start ? now() - run.stint_start : 0);
}

/** Gap to the fastest: "fastest", "+42s", "+0:41" (h:mm). */
export function gapText(gap) {
  if (gap == null) return "";
  if (gap <= 0) return "fastest";
  if (gap < 60) return `+${Math.round(gap)}s`;
  const m = Math.round(gap / 60);
  return `+${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`;
}

/** Split time "h:mm" from race start. */
export function splitText(t) {
  if (t == null) return "—";
  const m = Math.floor(t / 60);
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`;
}

/**
 * Character problems to show on a card:
 *  same:      another card follows the same character
 *  pinnedAway another card is pinned to a character from this player's log, so this card
 *             has nothing to follow
 */
export function conflictOf(p) {
  const st = p?.state || {};
  const others = Object.values(state.players).filter((q) => q.name !== p.name);
  if (st.character) {
    const same = others.filter((q) => q.state?.character === st.character);
    // Partied players see the same level-ups: two cards on one name is normal until the hub
    // has decided (a few seconds). p.conflict = it can't, someone has to pick.
    const stuck = p.conflict || same.some((q) => !q.online || (st.follow_mode === "manual" && q.state.follow_mode === "manual"));
    if (same.length && stuck) return { kind: "same", character: st.character, with: same.map((q) => q.name) };
    if (p.conflict) return { kind: "unsure", character: st.character, with: p.conflict.with };
  } else {
    const mine = (st.seen || []).map((c) => c.name);
    const q = others.find((o) => o.state?.follow_mode === "manual" && mine.includes(o.state.character));
    if (q) return { kind: "pinnedAway", character: q.state.character, by: q.name };
  }
  return null;
}

/** The warning on a card, in one line (HTML-escaped by the caller). */
export function conflictText(c) {
  if (c.kind === "same") return `Same character as ${joinNames(c.with)}’s card`;
  if (c.kind === "unsure") return `Not sure it’s ${c.character}: same level-ups as ${joinNames(c.with)}’s PC`;
  return `${c.by}’s card is pinned to ${c.character}, from this log`;
}

/** What "Automatic" would follow right now for this player (for the picker). */
export function autoCandidate(p) {
  const st = p?.state || {};
  if (st.follow_mode !== "manual" && st.character) return st.character;
  const seen = (st.seen || []).filter((c) => !c.excluded);
  seen.sort((a, b) => b.recent - a.recent || b.last_ts - a.last_ts);
  return seen[0]?.name || null;
}

export const SPLIT_BUCKETS = [
  { key: "map", label: "Maps", color: "var(--split-maps)" },
  { key: "boss", label: "Bosses", color: "var(--split-bosses)" },
  { key: "league", label: "League", color: "var(--split-league)" },
  { key: "hideout", label: "Hideout", color: "var(--split-hideout)" },
];

/** Endgame time per activity (seconds and %), including the stint in progress. */
export function timeSplit(p) {
  const st = p?.state || {}, eg = st.endgame || {}, z = st.zone;
  const t = { ...(eg.time_by || {}) };
  if (z?.entered_at && p.online) {
    const cur = eg.current;
    const b = cur?.stint_start ? cur.kind
      : (z.kind === "town" || z.kind === "hideout") ? "hideout"
      : ["map", "boss", "league"].includes(z.kind) ? z.kind : null;
    if (b) t[b] = (t[b] || 0) + Math.min(now() - z.entered_at, b === "hideout" ? 600 : 3600);
  }
  const total = SPLIT_BUCKETS.reduce((a, b) => a + (t[b.key] || 0), 0);
  return SPLIT_BUCKETS.map((b) => ({
    ...b, seconds: t[b.key] || 0, pct: total ? Math.round(100 * (t[b.key] || 0) / total) : 0,
  }));
}

/** Players' display names joined: "Kolby & Mira", "A, B & C". */
export function joinNames(names) {
  if (names.length <= 1) return names[0] || "";
  return names.slice(0, -1).join(", ") + " & " + names[names.length - 1];
}

/** The race clock mode in use: "shared" (one race clock) or "personal" (each player's own). */
export const clockMode = () => state.settings?.clock?.mode || "shared";

/**
 * A player's own clock (per-player mode): seconds since their character entered the
 * first zone (Twilight Strand, Riverbank), or only time played with "pause when away" (game closed, AFK and
 * silences beyond the threshold don't count). {known:false} before the character's start.
 */
export function personalClock(p) {
  const c = p?.state?.clock;
  if (!c || c.start == null) return { known: false, seconds: 0, paused: false };
  const pause = state.settings?.clock?.pause_away ?? true;
  const t = now();
  if (!pause) return { known: true, seconds: t - c.start, paused: false };
  const since = Math.max(0, t - (c.last_ts || t));
  const away = !p.online || c.afk || since > (c.cap || 1200);
  return { known: true, seconds: (c.active || 0) + (c.afk || !p.online ? 0 : Math.min(since, c.cap || 1200)), paused: away };
}
