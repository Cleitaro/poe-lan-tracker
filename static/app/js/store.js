// Live data shared by every view: one WebSocket to the hub, one copy of the state,
// and change notifications batched so bursts of updates redraw at most ~5 times a second.

const MIN_RENDER_GAP_MS = 200;

export const state = {
  connected: false,
  players: {},        // name -> {name, color, sigil, slot, online, state, together, conflict}
  events: [],         // newest last
  race: {},           // {mode, start, since, effective_start}
  settings: null,     // TV & race settings (see settings.py)
  summary: {},        // race summary from the hub: lanes, acts/levels splits, records
  moments: [],        // takeovers waiting to be shown on the TV (oldest first)
  hubUrl: "",
  offset: 0,          // hub clock - local clock, seconds
  layout: [],         // campaign acts: [{act, label, zones:[{id, name, level, waypoint, town}]}]
  // The race's game (Path of Exile 1 or 2): number of acts, the endgame "act", act names.
  game: { id: "poe1", name: "Path of Exile", acts: 10, end: 11, labels: {}, shorts: {} },
  games: [],          // games the hub knows: [{id, name}]
  library: null,      // sounds: {builtin, files, events (catalogue), total, skipped, limits}
  playerSounds: {},   // player name -> their own sounds: {event key: {sound, vol, tts}}
  guides: { builds: [], active: {}, total: 0, limits: {} },   // leveling guides: builds, and who follows which
};

/** A player's builds, by name. */
export const buildsOf = (player) => state.guides.builds.filter((b) => b.owner === player);
/** The build a player's viewer follows, or null. */
export const guideFor = (player) =>
  state.guides.builds.find((b) => b.id === state.guides.active?.[player]) || buildsOf(player)[0] || null;
export const buildById = (id) => state.guides.builds.find((b) => b.id === id) || null;

// Sounds to play now (not tied to a takeover).
const soundListeners = new Set();
export const onSound = (fn) => { soundListeners.add(fn); return () => soundListeners.delete(fn); };
// Takeovers as they arrive, updates included (screens other than the TV only want their sound).
const momentListeners = new Set();
export const onMoment = (fn) => { momentListeners.add(fn); return () => momentListeners.delete(fn); };

// Feed events as they arrive: fn(event, changed). Not the ones already there on (re)connecting.
const eventListeners = new Set();
export const onEvent = (fn) => { eventListeners.add(fn); return () => eventListeners.delete(fn); };

/** Current time on the hub's clock (epoch seconds). */
export const now = () => Date.now() / 1000 + state.offset;

/** Players in a stable order: by identity slot (join order). */
export const playerList = () =>
  Object.values(state.players).sort((a, b) => (a.slot ?? 99) - (b.slot ?? 99) || a.name.localeCompare(b.name));

// ------------------------------------------------------------------ change notifications
const listeners = new Set();
let pending = false, lastRun = 0;

export function subscribe(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

function changed() {
  if (pending) return;
  pending = true;
  const wait = Math.max(0, MIN_RENDER_GAP_MS - (performance.now() - lastRun));
  setTimeout(() => requestAnimationFrame(() => {
    pending = false;
    lastRun = performance.now();
    for (const fn of listeners) {
      try { fn(state); } catch (e) { console.error(e); }
    }
  }), wait);
}

// ------------------------------------------------------------------ connection
function handle(msg) {
  switch (msg.type) {
    case "full":
      state.offset = msg.server_time - Date.now() / 1000;
      state.players = Object.fromEntries(msg.players.map((p) => [p.name, p]));
      state.events = msg.events || [];
      state.race = msg.race || {};
      state.settings = msg.settings || null;
      state.playerSounds = msg.player_sounds || {};
      state.summary = msg.summary || {};
      state.hubUrl = (msg.hub_url || "").replace(/^https?:\/\//, "");
      if (msg.library) state.library = msg.library;
      if (msg.guides) state.guides = msg.guides;
      if (msg.game) state.game = msg.game;
      if (msg.games) state.games = msg.games;
      if (msg.layout) state.layout = msg.layout;
      break;
    case "guides":
      state.guides = msg.guides;
      break;
    case "library":
      state.library = msg.library;
      break;
    case "player_sounds":
      state.playerSounds = { ...state.playerSounds, [msg.player]: msg.events };
      break;
    case "sound":
      for (const fn of soundListeners) {
        try { fn(msg.sound); } catch (e) { console.error(e); }
      }
      return;
    case "player":
      state.players[msg.player.name] = msg.player;
      break;
    case "event":
      for (const fn of eventListeners) {
        try { fn(msg.event, !!msg.replace); } catch (e) { console.error(e); }
      }
      if (msg.replace) {                       // e.g. partied players merged into one event
        const i = state.events.findIndex((e) => e.id === msg.event.id);
        if (i >= 0) state.events[i] = msg.event;
        break;
      }
      state.events.push(msg.event);
      if (state.events.length > 400) state.events.splice(0, state.events.length - 400);
      break;
    case "settings":
      state.settings = msg.settings;
      break;
    case "summary":
      state.summary = msg.summary;
      break;
    case "moment": {
      // A moment with a known id is an update (e.g. a partner joined "first to Act 7").
      const i = state.moments.findIndex((m) => m.id === msg.moment.id);
      if (i >= 0) state.moments[i] = { ...state.moments[i], ...msg.moment };
      else state.moments.push({ ...msg.moment, receivedAt: Date.now() });
      if (state.moments.length > 20) state.moments.splice(0, state.moments.length - 20);
      for (const fn of momentListeners) {
        try { fn(msg.moment); } catch (e) { console.error(e); }
      }
      break;
    }
    case "race":
      state.race = msg.race;
      break;
    default:
      return;
  }
  changed();
}

export async function connect() {
  try {
    state.layout = await (await fetch("/api/zones")).json();
  } catch (e) {
    console.warn("zones not loaded", e);
  }
  const open = () => {
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/view`);
    ws.onopen = () => { state.connected = true; document.body.classList.remove("offline"); changed(); };
    ws.onclose = async () => {
      state.connected = false;
      document.body.classList.add("offline");
      changed();
      try {
        // Online mode: a new room key (or a forgotten cookie) shows the key page instead.
        if ((await fetch("/api/zones", { cache: "no-store" })).status === 401) { location.reload(); return; }
      } catch { /* hub down: keep trying */ }
      setTimeout(open, 2000);
    };
    ws.onmessage = (m) => handle(JSON.parse(m.data));
  };
  open();
}

// ------------------------------------------------------------------ actions
function guidesReply(out) {
  if (out?.guides) { state.guides = out.guides; changed(); }
  return out;
}

async function upload(path, file, fields, tooBig) {
  const fd = new FormData();
  for (const [k, v] of Object.entries(fields)) fd.append(k, String(v));
  fd.append("file", file, file.name || "screenshot.png");
  const res = await fetch(path, { method: "POST", body: fd });
  if (!res.ok) throw new Error(res.status === 413 ? tooBig : await res.text());
  return res.json();
}

async function post(path, body) {
  const res = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export const actions = {
  /** Save TV & race settings (the hub validates and pushes them to every screen). */
  saveSettings: (settings) => post("/api/settings", settings),
  /** action: start | auto | reset_all | clear_events | forget_offline */
  race: (action) => post("/api/race", { action }),
  /** character null = back to automatic detection */
  setCharacter: (player, character) => post("/api/character", { player, character }),
  /** Sound library: changes are saved on the hub right away. */
  uploadSound: async (file, name) => {
    const fd = new FormData();
    fd.append("file", file, file.name);
    if (name) fd.append("name", name);
    const res = await fetch("/api/sounds", { method: "POST", body: fd });
    if (!res.ok) throw new Error(res.status === 413 ? `${file.name} is bigger than 2 MB: the limit per sound.` : await res.text());
    const out = await res.json();
    state.library = out.library;
    return out.id;
  },
  renameSound: async (id, name) => { state.library = await post(`/api/sounds/${encodeURIComponent(id)}`, { name }); },
  deleteSound: async (id) => {
    const res = await fetch(`/api/sounds/${encodeURIComponent(id)}`, { method: "DELETE" });
    if (!res.ok) throw new Error(await res.text());
    state.library = await res.json();
  },
  rescanSounds: async () => { state.library = await post("/api/sounds/rescan", {}); },
  /** One player's own sounds, replacing their previous ones (events left out = like everyone). */
  savePlayerSounds: (player, events) => post(`/api/players/${encodeURIComponent(player)}/sounds`, { events }),
  /** Leveling guides: saved on the hub right away. Each returns the hub's answer. */
  createGuide: async (owner, name = "", copyFrom = null, game = null) =>
    guidesReply(await post("/api/guides", { owner, name, copy_from: copyFrom, game: game || state.game.id })),
  followGuide: async (player, build) => guidesReply(await post("/api/guides/active", { player, build })),
  updateGuide: async (bid, body) => guidesReply(await post(`/api/guides/b/${encodeURIComponent(bid)}`, body)),
  deleteGuide: async (bid) => {
    const res = await fetch(`/api/guides/b/${encodeURIComponent(bid)}`, { method: "DELETE" });
    if (!res.ok) throw new Error(await res.text());
    return guidesReply(await res.json());
  },
  addGuidePicture: async (bid, act, file, caption = "") =>
    guidesReply(await upload(`/api/guides/b/${encodeURIComponent(bid)}/pictures`, file, { act, caption },
      "That picture is bigger than 5 MB: the limit.")),
  importGuide: async (owner, file) => guidesReply(await upload("/api/guides/import", file, { owner }, "That file is bigger than 60 MB.")),
  /** World maps (static/maps/): pictures, pins and framing. Changes need a hub with --edit-maps. */
  getMaps: async () => {
    const res = await fetch("/api/maps", { cache: "no-store" });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  updateMap: (game, act, body) => post(`/api/maps/${game}/${act}`, body),
  setMapImage: (game, act, file) => upload(`/api/maps/${game}/${act}/image`, file, {}, "That picture is bigger than 5 MB: the limit."),
  exportHref: (bid) => `/api/guides/b/${encodeURIComponent(bid)}/export`,
};
