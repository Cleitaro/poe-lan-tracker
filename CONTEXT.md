# PoE LAN Tracker: context for a new conversation

> **Starting a new conversation:** open the repository folder (`git pull` first) in Claude Code. It reads `CLAUDE.md` by itself; ask it to read this file too, then say which feature you want. The code on `main` is the source of truth. This file explains the what, why and how.

## 0. Where things stand (Jan 1, 2027)

- **Used for real once:** the PoE 2 1.0 launch LAN on Dec 11, 2026. The user's verdict: it "worked pretty well".
- **Last release:** v0.3.0 (Dec 31, 2026). `main` has nothing newer, apart from these notes. New since v0.2.0:
  - PoE 2 1.0 data: Acts 5–6, Conquerors league (#10, §7d)
  - French client (#11, §4)
  - `/classic` removed (#12)
  - sounds on any screen (#13, §7f)
  - per-player sounds (#14, §7g)
  - fix for partied players' cards swapping characters (#15, §4)
  - world map: editor and the six maps (#17), `/map` page (#18), banners and the TV scene (#19) (§7h)
- **To get these on the LAN PCs:** update and restart the hub for all of them (copy `hub_state.json`, `sounds/` and `guides/` over). The player PCs also need the new agent (`poe-agent.exe` or the files) for the PoE 2 data and the French client. The v0.3.0 `.exe` was built by GitHub and not run on a Windows PC yet.
- **Only open issue:** #6, leveling guide phase 3. Everything left to do or check is in §9; how to add a feature is in §11.

## 1. What it is

A live dashboard for a **Path of Exile 1 or Path of Exile 2 LAN party league start**, with 3–6 players on the same network, or online (§7e).

- **What it shows per character:** zone, act, level, class, deaths, time in zone and party grouping.
- **Campaign race:** act and level splits, gaps, rankings and records.
- **Endgame:** maps, tiers, bosses, league mechanics and a time split.
- **Where it is viewed:** each player's PC, a dedicated TV and phones.

**ToS-safe by design.** The agent **only reads `Client.txt`**, the game's log file. It never reads memory, never sniffs packets, never sends input and never touches the game process. The minimap/screen capture idea was dropped on purpose.

## 2. Architecture

```
[each gaming PC]  agent.py --tails Client.txt--> WebSocket /ws/agent --+
                                                                      |
                                    hub.py (aiohttp, port 8765) <-----+
                                    - UDP beacon on 8766 (agents auto-discover the hub)
                                    - state persisted to hub_state.json
                                    - settings (settings.py), race summary (race.py),
                                      moments/takeovers (moments.py)
                                    - WebSocket /ws/view --> browsers (desktop / TV / phone)
```

- **Requirements:** Python 3.10+ and `aiohttp>=3.9`, with no other dependencies. On Windows, use the `py` launcher and the `.bat` helpers.
- **Hub ↔ agent:**
  - The hub corrects clock skew from agents using the timestamp keys listed in `TS_KEYS` in hub.py.
  - The hub sends `{"type":"clock","cap":...}` to agents, on hello and on any settings change.
- **Frontend:** vanilla ES modules, no build step (`static/app/`). The first UI (`/classic`) was removed on Dec 29, 2026 (issue #4), after the v2 UI was used for the Dec 11 LAN.

## 3. Files

| File | Role |
|---|---|
| `games.py` | Game profiles (`poe1`, `poe2`): `acts`, `end` (= acts+1, the endgame "act"), `end_after`, `start_zone`, `lookup()`, `map_tier()`, `counts_as_end()`, `label()`/`short()`, `profile()`, log paths, `detect(path, sample)`. PoE 2 `_guess()` places unknown `G<n>_…` areas in Act n. |
| `zones_poe2.json`, `endgame_poe2.json`, `mechanics_poe2.json`, `tools/build_poe2_data.py` | PoE 2 data from the repoe-fork/poe2 export (1.0.1.2.2, Dec 29, 2026): Acts 1–6, `end_after` = 6; trials and duplicate-layout zones in `extra`. |
| `agent.py` | Tails Client.txt, parses it with logparse and sends state to the hub. `find_strand()` replays from the last `area "1_1_1"` (Twilight Strand) line, scanning up to 200 MB back. |
| `logparse.py` | Parses Client.txt lines into player state and events. It also holds the per-player clock functions (`_empty_clock`, `set_cap`, `_tick`, `_start_clock`). |
| `hub.py` | aiohttp server: routes (`make_app()`), WebSockets, persistence, conflict resolution for character identification, summary updates. |
| `access.py` | Online mode: room key (`new_key()`), join links (`join_link()`, `parse_hub()`), the key-check middleware and the "Room key" page. |
| `tunnel.py`, `start_hub_online.bat` | Online mode: the Cloudflare quick tunnel (`Tunnel`, `find_cloudflared()`) and the hub's online launcher. |
| `race.py` | `summary(players, start, zone_counts, since=None, clock=None)`: lanes, act/level splits, gaps, records. Also `personal_time()`. |
| `moments.py` | `RaceRules`: highlights, "firsts"/"fastest", party merges, TV takeover queue. |
| `settings.py` | `DEFAULTS` plus validation: TV scenes, takeovers, clock and sounds. |
| `sounds.py` | Sounds: `CATALOGUE` of 18 events, `clean()`, `candidates()` (most specific first), `pick()`, and `Library` (uploads in `sounds/`). |
| `static/sounds/*.wav`, `tools/build_sounds.py` | 10 built-in sounds, generated with the standard library. |
| `guides.py` | Leveling guides: `Guides` class, builds (`id`, `owner`, `name`, `game`, `acts: {"1".."<last act of the game>": [{img, caption}]}`) and `active` (player → build id) in `guides/builds.json` (version 2; version 1 still loads), pictures in `guides/img/<sha1[:12]>.<ext>`; unused pictures deleted on save. `create` (empty / `copy_from` any build), `set_active`, `export` / `import_zip`. |
| `static/app/js/views/guide.js`, `guide-edit.js`, `css/guide.css` | Guide viewer (`/guide`, `/guide/<player>`) and editor (`/guide/edit?player=`). |
| `worldmap.py`, `static/maps/`, `static/app/js/views/map-edit.js`, `css/map.css` | World map pictures and zone pins, and their editor; `WorldMaps.place()` = where a player is on the map (§7h). |
| `static/app/js/views/map.js`, `static/app/js/map-layout.js` | The world map page (`/map`) and its layout: rotation, shared waypoints and label placing (no DOM, tested with node). |
| `static/app/js/world-map.js`, `static/app/js/notices.js` | The map drawing shared by `/map` and the TV, and the banner queue (§7h). |
| `start_solo.bat` | Solo mode: hub with `--state solo_state.json` + agent `--solo` (localhost, not saved in agent_config.json). |
| `static/app/js/audio.js` | Playback: priority, 2 s drop window, per-event cooldown, 10 s cut, voice (speechSynthesis), per-TV mute/volume in localStorage. |
| `zones.py`, `zones.json`, `endgame.json`, `mechanics.json` | Zone/act data, endgame map/boss data and league mechanics. Generated by `tools/build_zones.py` and `tools/build_endgame.py`. |
| `simulator.py` | Writes fake Client.txt logs. Options: `--delay`, `--afk-after`, `--afk-sec`. A party shares its route and pace (`--rng`), but each player's level-ups and deaths are their own, and they have one level-up alone before grouping. |
| `demo.py` | Runs the hub plus 5 simulated players: Thorne, Sable, Kolby, Mira, and Oren, who joins late and goes AFK. |
| `start_hub.bat`, `start_agent.bat`, `start_demo.bat`, `allow_firewall.bat`, `build_agent_exe.bat` | Windows helpers. |
| `static/app/js/store.js` | State store. Redraws are throttled to about 5 per second. |
| `static/app/js/ui/dom.js` | `patch()`: diffs HTML per section and restores focus. |
| `static/app/js/live.js` | `live()` and `playerClock()` timers, filled by `tickLive()`. |
| `static/app/js/main.js` | Boot. No redraw while a pointer is held. Switches to the phone view at ≤700 px. |
| `static/app/js/router.js` | Routes: `/`, `/race`, `/endgame`, `/events`, `/tv`, `/player/<name>`, `/guide`, `/guide/<name>`, `/guide/edit`. |
| `static/app/js/model.js` | Derived data: `clockMode`, `personalClock`, … |
| `static/app/js/views/desktop.js`, `player.js`, `phone.js`, `tv.js` | Views. |
| `static/app/js/tv/scenes.js` | TV scenes: Race, Endgame and "The Night so far". |
| `static/app/js/ui/settings.js`, `picker.js` | Settings dialog and the character picker. |
| `static/app/js/screen-sound.js`, `tabs.js`, `ui/sound-control.js` | Sounds on screens other than the TV (§7f). |
| `static/app/js/ui/player-sounds.js`, `ui/sound-parts.js` | A player's own sounds (§7g). |
| `static/app/js/format.js`, `sigils.js`, `ui/icons.js` | `esc()` and time formats; player shapes; icons. |
| `.github/workflows/ci.yml`, `release.yml` | CI on every PR (tests on Windows + Linux with Python 3.10 and 3.13, JS syntax). A `v*.*.*` tag builds `poe-agent.exe` and the zip, and publishes a release. |
| `static/app/css/*` | `tokens.css` (design tokens), `base.css`, `desktop.css`, `tv.css`, `phone.css`, `dialogs.css`, `guide.css`. |
| `tests/test_step2.py`, `tests/test_clock.py`, `tests/test_sounds.py`, `tests/test_guides.py`, `tests/test_poe2.py`, `tests/test_online.py`, `tests/test_french.py`, `tests/test_tabs.py`, `tests/test_player_sounds.py`, `tests/test_characters.py`, `tests/test_worldmap.py`, `tests/test_map_layout.py`, `tests/test_notices.py` | 130 unittest tests (`test_tabs.py`, `test_map_layout.py` and `test_notices.py` run a `.mjs` file with node, skipped without it). Run them with `python3 -m unittest discover -s tests`. All pass. |

## 4. Log parsing (Client.txt)

| Line | Meaning |
|---|---|
| `Generating level N area "ID" with seed S` | Zone change. Entering Act N+1 means **Act N is finished**. Act "11" means endgame reached. |
| `: Name (Class) is now level N` | Level-up. This also identifies the character. |
| `: Name has been slain.` | Death. |
| `***** LOG FILE OPENING *****` | Game (re)started, so a session boundary. |
| `: AFK mode is now ON/OFF` | AFK. |
| NPC speaker lines | Used for boss detection. |

- **New character:** returning to the Twilight Strand after leaving Act 1 means a new character. Act splits and endgame stats reset.
- **Character identification:**
  - Each player can use auto mode or pin a name.
  - The hub resolves conflicts (`Hub.resolve_characters`, `tests/test_characters.py`). Fixed Dec 29, 2026: partied cards could show each other's character. Both PCs see a level-up but report it a moment apart; the first to report looked like the owner, the other was told to ignore its own character, and ties kept the wrong choice. Now a name is decided only after `SETTLE` (2 s) without news about it; "recent" counts within 2 of each other are equal (two level-ups can be logged in another order), then the total decides; a tied name goes to the only PC that doesn't own another one; else `conflict` on the player records, which the cards show (`conflictOf()` kinds `same` and `unsure`). A manual choice counts at once.
  - The dashboard has a picker.
- **French client (Dec 29, 2026, issue #3):** `vient de mourir.`, `Le mode Absent (AFK) est désormais activé / désactivé`, `a atteint le niveau N.` and `Vous êtes à présent dans : X.` (that line can start with `<<set:M>>` display tags). The wording comes from the game's own text (PoE 2) and real French PoE 1 lines (the poe-log-events test data). Mechanics: French NPC names in `mechanics*.json`; not found yet: The Elder, and the full names of Tujen, Rog and Gwennen. The game's class names stay in the client's language. Not checked yet with a full French log.
- **Known gap:** other languages (deaths and AFK).

## 5. Race clock (global setting)

`settings.clock = {mode: "shared" | "personal", pause_away: true, silence_min: 20}`

**Shared mode (default).** Every player is timed from one race start. "First to finish Act N" goes to whoever finished the act first.

**Personal mode.** Each character's clock starts when that **new character enters the Twilight Strand**.

- Clock state per player: `state.clock = {start, active, last_ts, afk, cap}`.
- `_tick()`:
  - ignores backward timestamps
  - adds `min(gap, cap)` unless the player is AFK
  - on a session line, resets without adding anything
- Act times are stored in `act_active` and level times in `level_active`, in active seconds.
- **Pause-when-away rule** (approved, on by default):
  - nothing counts while the game is closed or the player is AFK
  - a safety net applies: a silence longer than `silence_min` (20 min by default, adjustable) is capped
  - a 5-minute rule was rejected because the log is quiet during maps
- Splits, gaps, lane ranking and records compare each player's own times, so a late joiner (even on day 2) isn't handicapped.
- Takeovers become **"Fastest to finish Act N"** (or "NEW FASTEST…" when someone beats the previous best) instead of "First to finish". "First to endgame" becomes "Fastest campaign".
- The desktop header shows "SESSION" and each player card shows its own clock with a PAUSED tag.

## 6. Act-split convention

Splits show **when each act was FINISHED**:

- **A1** = Act 1 completed, which is the time Act 2 was entered.
- **The last act** (A10 in PoE 1, A6 in PoE 2) = campaign time, which is the time endgame was entered.
- There is **no END column** any more.

How the code implements this:

- `race.py` makes one column per act of the game (`1..game.acts`); `_columns(..., shift=1)` gives when act k was finished: the earliest later act entered (`_finished`, §7d).
- Pace and gap use the last finished act. The campaign record uses the last act's split.
- Wording everywhere:
  - "finished Act N"
  - "FIRST TO FINISH ACT N"
  - "FASTEST TO FINISH ACT N"
  - "finished Act 3 together"
- Entering Act 1 creates no moment.
- In the UI, the split tables have one column per act, and the race lanes one more position for the endgame. Use `actList()` / `endAct()` from `model.js`.

## 7. UI v2 (Claude Design redesign, fully implemented)

The UI was done in 5 steps: foundations, hub, desktop, TV, phone. It was tested with Playwright at desktop 1440 px, TV 1920×1080 and iPhone 13.

**Desktop**

- **Header:** race/session clock.
- **Player cards:** zone, act, level, clock and party.
- **Campaign race:** one lane per player with gap to the fastest.
- **Endgame:** one row per mapper; Details shows the last 8 maps and the time split.
- **Splits panel:** Acts or Levels 70–100 tabs.
- **Events feed.**
- **Settings dialog.**
- **Reset:** starts a new race.

**TV**

- A 1920×1080 stage scaled to fit the screen.
- Scene rotation is set in settings, and empty scenes are skipped.
- Takeovers form a queue: same-topic moments are merged, there are at most 3, they are ordered by priority, and each lasts 10 s by default.

**Phone**

- Event labels: CAMPAIGN STARTED / FIRST TO FINISH ACT N / FASTEST ON ACT N / ACT N FINISHED.

## 7b. TV sounds

Decisions taken: events E1–E15 with their defaults (no overtake / death streak / AFK events); per-player overrides later; **TV only** plays sounds (since issue #8, other screens can too: §7f); limits 2 MB, 10 s, 50 files, 30 MB; `sounds/` folder next to `hub.py` with upload and "Rescan folder"; sounds sync with takeovers; built-in starter pack; voice (TTS) option; global quiet mode.

- **The hub decides.** After `RaceRules.process()`, `hub.play()` picks the sound with `sounds.candidates()` + `sounds.pick()`. Only fresh events (`MAX_MOMENT_AGE`). If the event created a new takeover, the sound goes in `moment["sound"]` and the TV plays it when the takeover appears; otherwise a `{"type":"sound"}` message is broadcast. Never in the full payload, so nothing replays.
- **Fallback:** the most specific event key that has a sound (or voice) plays; e.g. `death_boss` → `death`.
- **Settings:** `settings.sounds = {quiet, cooldown, map_tier, events: {key: {sound, vol, tts}}}`. Sound ids: `builtin:<name>` or an uploaded file name (sha1[:12] + ext). Unknown ids are cleaned to `None`; deleting a sound cleans settings and re-broadcasts them.
- **Records:** `moments.py` now sets `ev["record"]` when a fastest time beats a previous one.
- **UI:** settings dialog has two tabs, "TV & race" and "Sounds". The TV shows a "Click anywhere to enable sound" chip until the page has had a click (autoplay policy) and a mute/volume control on mouse move.

## 7c. Leveling guide (phases 1 and 2)

Decisions taken: browser page (second monitor / phone), one page per act, pictures + captions (2–3 expected, max 6), stops at the campaign, one build per player, editable from any desktop, solo mode via `start_solo.bat`, guides moved between PCs by copying the `guides/` folder (no export/import), limits 5 MB per picture and 200 MB total, PoB import later.

- **Act followed:** the highest key of `act_reached` (the endgame "act" → the last act with "campaign done"); falls back to `zone.act`. An act with no pictures shows the last earlier act with pictures.
- **API (phase 2, by build id):** `GET /api/guides` (`{builds, active, total, limits}`), `POST /api/guides` (`{owner, name?, copy_from?}`), `POST /api/guides/active` (`{player, build}`; only the owner's builds), `POST /api/guides/b/<id>` (`{name?, acts?}`: full replacement of the pages; acts left out are emptied), `DELETE /api/guides/b/<id>`, `POST /api/guides/b/<id>/pictures` (multipart `file`, `act`, `caption`), `GET /api/guides/b/<id>/export` (.zip: `build.json` with `format: "poe-lan-guide"` + `img/`), `POST /api/guides/import` (multipart `file`, `owner`; sizes checked before reading each member; bad pictures skipped). Pictures at `/guides/img/<name>` (cached forever: content-hashed). Changes broadcast `{"type":"guides"}`; the full payload has `guides`.
- **Phase 2 decisions (defaults taken):** up to 10 builds per player; the followed build is stored on the hub (every screen agrees) and can be switched from the editor, the viewer and the player page; "New build" starts empty or from any build on the hub (a copy owned by that player); import up to 60 MB; same build name for one player gets " (2)".
- **Editor UX:** paste (Ctrl+V) anywhere on the page, drop, or upload; captions saved on Enter/blur; ◀ ▶ reorder; two-click delete. First picture = biggest spot in the viewer (3 pictures: first spans two rows).
- **Next phases:** steps within an act, PoB import, always-on-top overlay window.

## 7d. Path of Exile 2

Decisions taken: keep both games, picked per race in the settings (`settings.game`); one game per race (agents of the other game are shown with a warning, not raced: `Hub.racers()`); the act structure is data-driven (decide the Interludes after 1.0); the LAN is the 1.0 launch (Dec 11, 2026); endgame = waystone tier + maps + pinnacle arenas + league mechanics; a real PoE 2 Client.txt will be checked later (the user will send one).

- **Profile everywhere:** `race.summary(..., game=)`, `RaceRules.process(..., game=)`, `sounds.candidates(..., end)`, `Tracker(character, game)`; the front end gets `game` (profile), `games` (all profiles) and `layout` in the full payload and uses `actList()`, `actShort()`, `actLabel()`, `endAct()`, `otherGame()` from model.js.
- **PoE 2 rules:** six acts; endgame counts only for kinds map/boss and once `end_after` was reached (a hideout can be claimed in Act 4); tiers T1 = 65 … T16 = 80; no "Uber" prefix; side-area labels (Expedition, Abyss) added to the run's mechanics.
- **Splits allow skipping:** finishing act k = the earliest later act entered (`race._finished`): a segment missing from the log shows the next one's time.
- **Act events carry `done`** (the act finished) and moments set `done_label` ("Act 5"); an act whose label isn't "Act N" gets "the …".
- **Agent:** `--game poe1|poe2|auto` (saved); `find_log(game)` picks the most recently written log; `game_of()` detects from the folder, else from area ids in the last MB; the start-zone marker for the replay comes from the game.
- **Guides:** builds have a `game` (old ones = poe1); the editor's act tabs follow the build's game; New build has a Game choice.
- **Demo:** `demo.py --poe2` (simulator `--game poe2`).
- **1.0 data (Dec 29, 2026, issue #1):** Acts 5 and 6 replaced the Interludes (`P<n>_…` ids are gone, so an Early Access character never gets an endgame split). `Conquerors_…` areas (the 1.0 league: villages from Act 1, castles in the endgame) are `league` areas labelled "Conquerors": they never start or end an act.
- **After a patch:** `py tools/build_poe2_data.py`, then copy `zones_poe2.json` + `endgame_poe2.json` to every agent PC (or ship a new `poe-agent.exe`) and restart. Until then, unknown `G<n>_…` zones are tracked as "Act n area".

## 7e. Online mode

Decisions taken (Dec 4, 2026, GitHub issue #7): one hub for LAN and remote players together; "LAN mode" (default, unchanged, no key) and "Online mode"; provider-agnostic (Tailscale, a tunnel or port forwarding), with a built-in Cloudflare quick tunnel in phase 2 (`hub.py --online` starts `cloudflared` if installed, plus `start_hub_online.bat`); one room key for everything (a read-only spectator link maybe later); no "remote" badge; sounds on remote screens = issue #8 (done, §7f).

- **Key:** 12 characters (no 0/o/1/l/i), saved as `key` in the hub state file so a restart keeps the join link; `--new-key` replaces it. `Hub.key` is None in LAN mode; `Hub.go_online(public_url, new_key)`.
- **Check (`access.middleware`):** everything but `/static/` needs the key: query `?key=`, header `X-Room-Key` (agents) or cookie `poe_key` (browsers: HttpOnly, SameSite=Lax, Secure behind HTTPS via `X-Forwarded-Proto`). A page opened with `?key=` sets the cookie and redirects to the same address without the key. Data routes answer 401; pages show the Room key page. The dashboard reloads to that page when its WebSocket closes and `/api/zones` answers 401 (key changed).
- **Agent:** `--join LINK` (or `--hub`, or the first-run prompt) saves the link in `agent_config.json` as `hub`; `parse_hub()` turns `https` into `wss`. In online mode the beacon carries the key (the LAN is trusted). After 30 s without the hub (console only, not solo), it offers to paste a new link (a stdin thread). Events stay in `Agent.pending` until sent.
- **Robustness:** each screen has its own send queue and sender task (`VIEW_BACKLOG` 300 messages, `SEND_TIMEOUT` 10 s): a slow phone never holds up the TV; a stuck one is dropped and reconnects. Agent sends go through `Hub.to_agent()` with the same timeout.
- **Demo:** `demo.py --online`.
- **Tunnel (phase 2, `tunnel.py`):** `hub.py --online` without `--public-url` runs `cloudflared tunnel --no-autoupdate --url http://localhost:<port>` when `find_cloudflared()` finds it (PATH, Program Files (x86)/Program Files/LOCALAPPDATA `cloudflared\cloudflared.exe`, or next to hub.py), reads the `https://….trycloudflare.com` address from its stderr (45 s timeout), keeps draining stderr, and starts a new tunnel 5 s after it stops (new address: the hub prints a "NEW Join link"). `start_hub_online.bat`. Without cloudflared the hub says to run `winget install Cloudflare.cloudflared` or give `--public-url`.
- **Checked Dec 4 through a real quick tunnel:** WebSockets work (105 live messages in 10 s to a viewer), an agent connects over `wss` with the header, a phone browser gets the Secure cookie and the live dashboard, and killing cloudflared brings a new tunnel. Cloudflare documents quick tunnels as "testing" with no uptime guarantee and a 200 in-flight request limit (far above a LAN night).

## 7f. Sounds on other screens

Decisions taken (Dec 29, 2026, GitHub issue #8): a speaker button in the page headers opens a small panel (switch + volume), not the settings window, because it is per screen; on every page (dashboard, player, guide, guide editor, phone); LAN and online mode, **off by default**; everyone's events, like the TV ("only me" is left for per-player sounds, issue #5); takeover sounds play **right away**, without a banner; phones included while the page is open.

- **Hub and TV rules unchanged.** The hub already sends every sound to every view. `screen-sound.js` listens to `onSound` and `onMoment` (store.js) and plays when the view isn't the TV. An updated takeover is sent again with its sound: it plays once per takeover id + sound `ts`.
- **Preferences:** `audio.js` has two sets in localStorage: `poe-tv-audio` (on by default) and `poe-screen-audio` (off by default). `useAudio(view)` picks one.
- **One tab per browser (`tabs.js`, tested with node):** tabs talk over a `BroadcastChannel` (Web Locks needs HTTPS, the LAN is plain http). TV first, then the tab opened first, among those able to play (on, clicked once, connected, not quiet). No heartbeat timers, since browsers slow them down in hidden tabs: each tab says "I got it" on every sound. A tab that crashed without a goodbye costs one missed sound, then the next one takes over.
- **iPhone:** a page may only play an audio element started by a tap, so `audio.js` reuses one element, started with silence on the first click. Its volume can't be changed by a page. **Not tried on a real iPhone yet.**
- **UI:** `<sound-control>` (`ui/sound-control.js`) is a custom element so that it survives the header redraws. Its CSS prefix is `ss-` (`snd-` is the settings' sound list).

## 7g. Per-player sounds

Decisions taken (Dec 29, 2026, GitHub issue #5): edited on the player's page, saved apart from the settings (the settings window saves everything at once, so two people would overwrite each other); every event about one player (not `act_together` and `race_start`, `sounds.SHARED`); the player's own sound wins over everyone's more specific one; cooldown per player for own sounds; kept under the player's name for both games; "Whose events" (everyone or one player) in the speaker panel.

- **Storage:** `Hub.player_sounds = {name: {key: {sound, vol, tts}}}`, only the events the player set, in the state file next to `settings` (not in the player records, which a race reset removes when offline). `sounds.clean_own()` checks it; a choice whose sound is no longer in the library is dropped (everyone's again).
- **Which sound (`sounds.pick(..., own)`):** the most specific key the player set decides. With a sound (or voice), it plays. With "no sound", only everyone's more specific keys are tried, then nothing. A merged event (several players) uses everyone's sounds.
- **Messages:** `POST /api/players/<name>/sounds` replaces one player's choices, broadcast as `{"type":"player_sounds","player","events"}`. A sound's `cool` is what its cooldown counts (`death:Mira` for an own sound, else the key). `players` is empty for the race start.
- **"Whose events":** `who` in `poe-screen-audio` (this browser only, never the TV), checked in `screen-sound.js`.
- **UI:** `ui/player-sounds.js` (the window), `ui/sound-parts.js` (shared with the settings' Sounds tab). `patchDialog()` (dom.js) keeps a dialog's scroll position when it is redrawn.

## 7h. World map

A page about where players are, not how fast they go. Path of Exile 2 only (the log gives the zone, never a position inside it). No new agent needed. Three PRs: **1. editor (done)**, **2. `/map` page (done)**, **3. banners and the TV scene (done)**.

Decisions taken (Dec 30, 2026):

- **Pictures** are committed in `static/maps/` (public repository, the user's choice). All six acts fit on one map screen each.
- **One shape for all acts: 3310 × 1534** (Dec 31, 2026; it was 16:9 at first). Some acts' waypoints are too spread out for 16:9. It is the game's map without its top and bottom bars. Rejected: 3310 × 1704 with the act tabs (they would have to be hidden) and a shape per act (the layout would jump at every rotation).
- **Editor** (`/map/edit`) only on a hub started with `--edit-maps`; the API answers 403 otherwise.
- **`/map` page** (PR 2): the map keeps its wide shape (3310 × 1534, 1920×890 on the TV), our own title goes above it and the strip below, so nothing covers a waypoint; edges faded into the background. Markers = the player's colour and shape + name, players at the same waypoint share it. Style C "Lit waypoint", picked by the user from three mockups: glow, ring and slow wave in the player's colour, name in Cinzel, level, zone name. Rotates through acts with an online player, in act order, 20 s each (a setting); clicking an act holds it, "Auto" resumes. Hideout, trial or league area during the campaign: dimmed at the last map position with the real place name. Endgame: a "Beyond the campaign" strip. Offline: dimmed, doesn't keep an act in the rotation. Everyone in the endgame: the last act's map with the strip. Phone: map at full width, player list below, no new tab.
- **Special cases:** position not known yet → dimmed at the town of the furthest act; race in PoE 1 → no links, and the page says it is for Path of Exile 2; nobody online → the act last played, or Act 1 with "Waiting for players". No ranks, gaps or takeovers on this page.
- **TV scene** (PR 3): "World map", on by default, second after The Race (last on a hub with saved settings). Only in a PoE 2 race; with "skip empty scenes", only with someone online in the campaign. One full pass: every act with players, `map.sec` each. Rejected: a fixed total time (some acts would wait minutes). Slim 95 px header (act, scene names, clock) and the player strip instead of the ticker, so the map keeps 1920×890.
- **Banners** (PR 3): deaths, acts finished by anyone, records, boss fights, milestone levels, campaign finished. In the band above the map (over the scene names on the TV, at the bottom under 1100 px wide), so they never hide a waypoint; the user saw mockups of this and of a bigger banner over the map. 6 s each, 3 s while others wait, dropped after waiting 30 s. The marker pulses if visible; the map never jumps to another act. One switch for all (`map.notices`), independent of the takeover switches: campaign deaths have no takeover by default. On the TV's map scene they replace the takeovers, with the same sounds; with the switch off, takeovers come back there.

How it works:

- **`worldmap.py`:** `static/maps/poe2.json` = `{acts: {"1": {image, v, size, crop, pins: {zone id: [x, y]}, off: [zone ids]}}}`. Positions are fractions of the whole picture, so a new resolution or framing doesn't move them. `crop` = `[x, y, width]`, always `worldmap.RATIO` (sent to the screens as `ratio` in `/api/maps`). `off` = checked, not on the map. An unreadable file is never overwritten.
- **Zones:** those of the campaign layout, plus the trials and `worldmap.PLACES` (Act 2's Lightless Passage and The Well of Souls: they have an icon but no act in the game's data), all `optional`. Second layouts of a zone (`G4_8b`…) have no pin of their own: use the zone with the same act and `index`.
- **API:** `GET /api/maps`; `POST /api/maps/<game>/<act>` `{pins?, crop?}` (only what is given changes); `POST /api/maps/<game>/<act>/image` (JPEG only: the browser converts, so no image library is needed).
- **Data (Dec 31, 2026):** 1.0 pictures and pins of all six acts, placed by the user. No icon ("off"): Root Hollow, Mawdun Mine, The Dreadnought's Wake, The Molten Vault, Library of Kamasa, The Trial of Chaos, Isle of Decay, Brinerot Cove; a player there stays at their last position.
- **Where a player is:** `WorldMaps.place(rec)` keeps `rec["map"] = {act, zone, here, end}` (called on load and in `push_players`; saved with the player, so a restart keeps the last place). `zone` is the pin's zone ID, `here: false` = dimmed, `end` = beyond the campaign. The abyss areas are act 7 (the endgame) in `games.lookup()`, so during the campaign their act comes from the pins. A race reset keeps positions; a new character forgets them.
- **`map-layout.js`:** `actsToShow()` / `nextAct()` (rotation), `groupNear()` (players share a waypoint by **distance**, because Utzaal, Aggorat and The Black Chambers are pinned next to The Drowned City, Apex of Filth and Temple of Kopec), `placeLabels()` (below, else above, right or left: least overlap with other names, players and icons).
- **`world-map.js`:** the picture, markers, player strip and banners, shared by `views/map.js` and `views/tv.js` (`drawMapScene`, `mapTick`). Redrawn twice a second (page) or once (TV) and on every update; `sync()` keeps one element per player so a marker glides (1.6 s) when the zone changes. A death shows for 6 s, from the events. All sizes use `--u` = 1 px of a 1920×1080 screen.
- **Banners:** `moments.py` puts `notice: true` on a fresh event. Screens only queue events that arrive while the map is on screen (`store.onEvent`), so nothing replays on opening or reconnecting. `notices.js` = the queue (no DOM, tested with node). A partner finishing the act too changes the banner's text.
- **TV pass:** `passStep()` in `map-layout.js`. The scene waits up to 15 s for its last banners, then moves on.
- **Setting:** `settings.map.sec` (20), the time per act; the TV scene uses it too.

## 8. Setup history and lessons

- **Windows:** Python is installed via the `py` launcher. Run `py -m pip install -r requirements.txt` first. A missing aiohttp caused the first demo crash.
- **Second machine couldn't reach `http://<hub-ip>:8765`:** this was the Windows firewall. `allow_firewall.bat` opens 8765/TCP and 8766/UDP. After that, the Mac reached the hub fine in Safari, over Wi-Fi to a wired hub.
- **Demo data:** the demo keeps its own state in `sim/demo_state.json` and never touches the real `hub_state.json`, but it does share the `sounds/` and `guides/` folders. Only one hub can use port 8765 at a time.
- **Earlier bugs that were fixed:**
  - active time exceeding wall time (out-of-order simulator timestamps)
  - a late joiner with no act times (Strand route order)
  - the TV lane label overlapping the player column
  - act splits off by one
  - partied players' cards showing each other's character (§4)

## 9. Open items / ideas

**To build**

1. **Leveling guide phase 3 (issue #6):** steps within an act, Path of Building import, always-on-top window. Three separate pieces: plan them one at a time.
2. New features and tweaks from the user.

**To check with real data or devices**

1. **The Dec 11 LAN logs** (on the players' PCs, not available yet): replay a real party through the hub. How often the game writes teammates' level-ups is not known, and the character detection (§4) depends on it. They would also check the PoE 2 1.0 data.
2. **A full real French log:** deaths, AFK, how NPC lines are written.
3. **Sounds** on a real iPhone and Android phone (§7f), and on the real TV (volume, browser voice). Picking a file with "Upload new…" in a player's Sounds window was not tried either.
4. **Online mode** with a friend outside the network (phone on 4G at least).

**Known limits**

- Automatic detection can follow a lower-level friend when helping them in an early zone (the area-level fit rule, same as PoE 1); pinning the character avoids it.
- Two players grouped from their very first level-up can have identical logs: both cards then show ⚠ until someone picks a character (§4).
- Deaths and AFK are read in English and French only.

**Already checked:** a real PoE 2 `Client.txt` (Dec 3; 94 MB, May–Dec 2026, versions 0.4–0.5.5, English client). Level-up, death, AFK and area lines match the PoE 1 formats, 9 new characters were detected correctly, and the campaign ended on the first map each time.

## 10. How the user and Claude work together

- The user is French and writes in English. Claude replies in English.
- **Plan first:** for a non-trivial change, Claude proposes a plan with numbered decision points and a recommended option for each. The user answers, then says "go".
- **One branch per change**, from an up-to-date `main` (`feature/…`, `fix/…`). Commit, open a PR, and merge (squash) **only when the user says so**, and only once CI passes. Never tag or publish a release unless asked.
- **Done means:** tests pass, new rules have tests, UI checked in a browser with the demo, README updated, this file updated for design decisions, and the demo's files in `sim/` removed.
- The user also works from a Windows PC; players are on Windows.

## 11. Adding a feature: where to start

| You want to… | Start here |
|---|---|
| Read something new from the log | `logparse.py` (`Tracker.feed()`: one line → state and events). Add the French wording too, and a test with real lines. The player PCs will need a new agent. |
| Add a rule, a record or a TV takeover | `race.py` (times and gaps) or `moments.py` (`RaceRules.process()`) |
| Add a setting | `settings.py` (`DEFAULTS` + validation), then `static/app/js/ui/settings.js` |
| Add a sound event | `sounds.py` (`CATALOGUE`, `candidates()`); settings and player windows list the catalogue |
| Add a route or a live message | `hub.py`: `make_app()`; `broadcast({"type": …})`, handled in `static/app/js/store.js`; also put the data in the `full` payload, for screens that connect later |
| Add a page or a panel | `router.js`, `views/`, helpers in `model.js`, colours and sizes in `css/tokens.css`. Pass log text through `esc()`. |
| Add a data file | also list it in `build_agent_exe.bat` **and** `.github/workflows/release.yml` if the agent needs it |
| Support something in one game only | `games.py` profile; never hard-code act numbers |

Questions worth asking for every feature: does it only need `Client.txt`? PoE 1, PoE 2 or both? Which screens (desktop, TV, phone)? What happens for a late joiner, in personal clock mode, in online mode, and when a log is replayed? Does it need a new agent on the player PCs?
