# Exile LAN Tracker — notes for Claude Code

A live dashboard for a **Path of Exile 1 or 2 LAN league start** (3–6 players on one network). Each player's PC runs an **agent** that tails the game's `Client.txt` and sends state to a **hub**. The hub serves the dashboard to desktops, a TV and phones. `CONTEXT.md` has the full design history and every past decision: read §0 (where things stand) and §11 (where to start for a new feature) first, then the section of the feature you change.

## Hard rules

- **ToS-safe by design.** The agent only reads `Client.txt`. Never read game memory, sniff packets, send input, capture the screen or touch the game process. Don't propose features that would.
- **Dependencies:** Python 3.10+ and `aiohttp>=3.9` only. Front end: vanilla ES modules, **no build step**, no npm. Don't add dependencies without asking.
- **Windows first:** players run the `.bat` helpers with the `py` launcher; `build_agent_exe.bat` bundles the data files with PyInstaller (add any new data file there **and** in `.github/workflows/release.yml`).
- **Never commit** runtime or personal data: `hub_state.json`, `solo_state.json`, `agent_config.json`, `sim/`, `sounds/` (uploaded sounds), `guides/` (guide pictures), any `Client.txt`, `dist/`, `build/`, `__pycache__/`.

## How the user works

- The user is French and writes in English. **Reply in English.**
- For any non-trivial change: first propose a **plan with numbered decision points** (with a recommended option). The user answers with numbered decisions, then says "go". Don't start building before that.
- A change is done when: tests pass, README (and `CONTEXT.md` for design decisions) are updated, and UI changes were checked in a browser (run `demo.py`, look at desktop 1440 px, TV 1920×1080, phone ~390 px).
- **Git:** one branch per change from an up-to-date `main`, then a PR. Commit, open the PR and merge (squash, once CI passes) only when the user says so. **Never tag or publish a release unless asked** (a `v*.*.*` tag publishes one).

## Commands

On a Mac use `python3`, on Windows `py`.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests          # 130 tests, all must pass (three need node)
python demo.py                                # hub + 5 simulated players → http://localhost:8765
python demo.py --poe2                         # same night in Path of Exile 2
python hub.py                                 # real hub (port 8765, UDP beacon 8766)
python hub.py --online                        # online mode: room key + join link; opens a Cloudflare tunnel if cloudflared is installed
python hub.py --online --public-url URL       # online mode with your own address (Tailscale, port forwarding)
python demo.py --online                       # demo in online mode
python hub.py --edit-maps                     # allow the world map editor (/map/edit)
python agent.py --game poe2                   # agent on a player PC (auto-detects the game by default)
python tools/build_poe2_data.py               # refresh PoE 2 zone/endgame data (needs internet)
```

Pages: `/` desktop, `/tv`, `/race` `/endgame` `/events` (phone), `/player/<name>`, `/guide`, `/guide/<player>`, `/guide/edit`, `/map` (world map, PoE 2), `/map/edit` (hub started with `--edit-maps`).

## Architecture (where things live)

| Area | Files |
|---|---|
| Log parsing | `logparse.py` (`Tracker(character, game)`: lines → state + events, per-player clock) |
| Games | `games.py` (profiles `poe1`/`poe2`: acts, `end` = endgame "act", `end_after`, start zone, `lookup()`, map tiers, log paths, `detect()`); data `zones*.json`, `endgame*.json`, `mechanics*.json`; `zones.py` = PoE 1 shim |
| Agent | `agent.py` (finds/tails the log, `--game`, `--solo`, replays from the character's start) |
| Hub | `hub.py` (aiohttp routes in `make_app()`, WebSockets `/ws/agent` `/ws/view`, persistence, `racers()` = players of the race's game) |
| Online mode | `access.py` (room key, join links, key-check middleware), `tunnel.py` (Cloudflare quick tunnel via `cloudflared`, host only), `start_hub_online.bat`; LAN mode = no key, unchanged |
| Race | `race.py` (splits = when each act was **finished**, gaps, lanes, records), `moments.py` (firsts, fastest, party merges, TV takeovers, map banners) |
| Settings | `settings.py` (defaults + validation; `game`, `tv`, `takeover`, `map`, `clock`, `sounds`) |
| Sounds | `sounds.py` (event catalogue, which event plays which sound, library in `sounds/`), `static/sounds/` built-ins (`tools/build_sounds.py`); on screens other than the TV: `static/app/js/screen-sound.js`, `tabs.js` (one tab per browser plays), `ui/sound-control.js`; a player's own: `Hub.player_sounds`, `sounds.pick(own=)`, `ui/player-sounds.js` |
| Leveling guide | `guides.py` (builds per player with a `game`, pictures in `guides/`, export/import .zip) |
| World map | `worldmap.py` (pictures, zone pins, framing in `static/maps/`, committed; `place()` = where a player is), `world-map.js` (map, markers, banners: shared by `/map` and the TV scene), `views/map.js` (`/map`), `map-layout.js`, `notices.js` (banner queue), `views/map-edit.js` (`CONTEXT.md` §7h) |
| Front end | `static/app/js/` — `store.js` (state, actions), `model.js` (derived data: `actList()`, `actShort()`, `endAct()`, `otherGame()`…), `router.js`, `views/` (desktop, player, phone, tv, guide, guide-edit), `tv/scenes.js`, `ui/` (dom `patch()`, settings dialog, icons), `audio.js`; CSS in `static/app/css/` (design tokens in `tokens.css`) |
| Simulation | `simulator.py` (fake `Client.txt`, `--game`), `demo.py` |

Key conventions:
- **Never hard-code 10 acts or "act 11".** Ask the game profile (`game.acts`, `game.end`) in Python and `model.js` helpers in JS.
- **The hub decides, screens display.** Rules (moments, sounds, race) live in Python and are unit-tested; JS renders.
- Only **fresh** events (`MAX_MOMENT_AGE`) create takeovers or sounds; replays never do.
- Splits tolerate skipped segments (`race._finished`): an act is finished when any later act is entered.

## Current state and next steps

- Path of Exile 2 **1.0** data is in (export 1.0.1.2.2, Dec 29, 2026): six acts, no Interludes. After a game patch, run `tools/build_poe2_data.py`, then copy `zones_poe2.json` + `endgame_poe2.json` to every agent PC.
- A real PoE 2 `Client.txt` was checked on Dec 3: formats match PoE 1 (English client). The French client's lines are supported too (`tests/test_french.py`).
- `main` is ahead of the last release (v0.2.0): see `CONTEXT.md` §0. The player PCs need a new agent for the PoE 2 1.0 data and the French client.
- To build: leveling guide phase 3 (issue #6). To check: the Dec 11 LAN logs, a full real French log, sounds on real phones. Details in `CONTEXT.md` §9.
