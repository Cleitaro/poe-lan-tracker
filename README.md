# Exile LAN Tracker (Path of Exile 1 and 2)

[![CI](https://github.com/Cleitaro/poe-lan-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/Cleitaro/poe-lan-tracker/actions/workflows/ci.yml)

A live dashboard for LAN league starts, from the first steps (the Twilight Strand, or the Riverbank in Path of Exile 2) to mapping. During the campaign it shows each player's level, class, current zone and act, time in zone, deaths, act split times, and who is in the same instance. In the endgame it shows map runs, tiers, boss attempts and where everyone's time goes. Updates appear in under a second.

```
[agent on each PC] --WebSocket--> [hub] --> dashboard in any browser / on the TV
 reads Client.txt                  one machine on the LAN
```

## Terms of service

The agent **only reads `Client.txt`**, the log file the game writes to disk, the same way Exile-UI / Lailloken UI and leveling trackers do. It does not read game memory, inspect network packets, send keys, or interact with the game process in any way. GGG never formally approves third-party tools, but log-file reading is the widely accepted safe approach.

## Requirements

- Python 3.10+ on the hub machine (and on each player PC, unless they use `poe-agent.exe` from the [releases](https://github.com/Cleitaro/poe-lan-tracker/releases/latest), see below)
- Everyone on the same LAN (Wi-Fi and cable mixed is fine, as long as it's the same router and not a guest network), or some or all players online: see [Playing online](#playing-online).
- **Run `allow_firewall.bat` once on every PC** (hub and players). It opens TCP 8765 and UDP 8766 for your local network only. Without it, Windows often blocks other PCs silently, especially when the network is set to "Public".

## Quick test without the game

```
start_demo.bat            (or: pip install -r requirements.txt && python demo.py)
```
Open http://localhost:8765. This starts a hub with five simulated players: three in the campaign and two already mapping. `start_demo.bat --poe2` (or `python demo.py --poe2`) plays the same night in Path of Exile 2. Two of the campaign players are partied, and 70% of each one's level-ups also land in the other's log, to show the character detection handling the worst case.

## League-start setup

1. **Hub (one machine).** Run `start_hub.bat` (or `python hub.py`). The console prints the dashboard URL, e.g. `http://192.168.1.20:8765`. For a Path of Exile 2 night, pick the game in the settings (gear → Race → Game) before the race starts.
2. **Each player PC.** Run `start_agent.bat` (or `python agent.py`). On first launch it asks for your name and finds `Client.txt` automatically (standalone, Steam or Epic default paths, for both games: the most recently written one). Otherwise it asks for the path. The answers are saved in `agent_config.json`. For Path of Exile 2, run `start_agent.bat --game poe2` once: it finds the PoE 2 log and remembers the game.
   The agent finds the hub on its own via UDP broadcast. If your Wi-Fi blocks broadcasts, use `python agent.py --hub 192.168.1.20:8765`.
3. **Displays.** Open the URL in any browser:
   - `http://<hub>:8765/`: dashboard for a second monitor; on a phone it becomes the phone layout automatically
   - `http://<hub>:8765/tv`: TV view, a 1920×1080 screen scaled to fit any TV
   - `http://<hub>:8765/player/<name>`: one player's details

### Agent options
| option | meaning |
|---|---|
| `--player NAME` | your name on the dashboard |
| `--character NAME` | pin the character to follow (default: automatic, see below). Can also be changed from the dashboard. |
| `--log PATH` | path to `Path of Exile/logs/Client.txt` (or `Path of Exile 2/logs/Client.txt`) |
| `--game poe1\|poe2\|auto` | which game this PC plays; saved. Default: from the log's folder and the area ids in it. With `poe2`, a saved PoE 1 log path is swapped for the PoE 2 one. |
| `--hub HOST:PORT` | skip auto-discovery (a join link works here too) |
| `--join LINK` | online: the join link the host shared (`https://…/?key=…`); saved |

### Which character is followed

Zones and map runs need no name: each PC's log only contains the zones of whoever plays on that PC. Level-ups and deaths do carry a name, so each agent picks one character to follow:

1. **Automatic (default).** The agent follows the name with the most level-ups among the last 20 level-up lines in its log. Your own character levels in your log every time; a teammate's line (if the game writes them at all) only appears while you're grouped. Ties keep the current choice, so it doesn't flip back and forth.
2. **The hub settles conflicts.** Each name can belong to only one PC. If two PCs see the same name, it goes to the one that pinned it, otherwise to the one with more recent level-ups for it, and the other agent ignores that name. It decides once a name has had no new level-up for 2 seconds, so the PC that reports first has no advantage. If one PC clearly owns its own character, the other name goes to the other PC. If the hub still can't tell (two players grouped from their very first level-up, so both logs are the same), both cards show a **⚠** warning: click the character on one of them and pick the right one, and the other card follows.
3. **Pick from the dashboard.** Each card shows the followed character with **AUTO** or **PINNED**. Click it to open **Character for <player>**: Automatic, one of the names that PC has seen (with class, level and recent level-ups), or a typed name. The dialog warns when a name is already on another card. The choice is sent to the agent and saved in its `agent_config.json`.
4. **Character switches.** In automatic mode, if a different name levels up at a level that fits the current area (±10) while the followed character clearly doesn't (more than 15 levels off), the agent switches right away. Logging in on an alt is picked up without any action.

Back in the Twilight Strand after leaving Act 1 = new character: act splits and endgame stats reset, and automatic mode re-detects the name. A pinned name stays pinned, so you can pin your league character before launch.

### Race clock
Choose in **TV & race settings → Race clock**:
- **Shared** (default): one clock for everyone.
  - **Auto start**: the race starts when the first player enters Act 1.
  - **Start race now**: manual start (e.g. at league launch).

  Splits are measured from the race start, and the fastest is whoever finished the act first.
- **Per player**: each player's clock starts when their **new character enters the Twilight Strand**.
  - Splits, gaps, lane ranking and records compare everyone's own times, so a late start (even on day two) isn't a handicap.
  - The header clock becomes **Session** (time since the first player started).
  - Each card, lane and player page shows the player's own clock.
  - "First to finish Act N" becomes **"Fastest to finish Act N"**: a takeover each time someone sets a new best time for an act.
  - "First to endgame" becomes **"Fastest campaign"**, and the campaign finish place ranks by own time.
  - **Pause when away** (on by default) doesn't count time with the game closed (detected when the game is relaunched), in AFK mode (`AFK mode is now ON/OFF` in the log), or after **20 minutes** with no log activity. The threshold is adjustable. Logs are quiet during long maps and boss fights, so don't set it too low. A paused clock shows a **PAUSED** tag.
  - After a restart, the agent rebuilds the clock from the character's Twilight Strand entry (up to 200 MB back in the log, so days are fine).

Act splits show when each act was **finished** (A1 = Act 1 completed, i.e. entering Act 2; A10 = campaign time). The fastest time per act is shown in gold in both modes.

### Hub state
The hub saves state to `hub_state.json`, so restarting it loses nothing. To start fresh, click **Reset** on the dashboard (removes offline players, clears events, resets the race clock) or delete the file. The demo uses its own file (`sim/demo_state.json`) and never touches the real one.

Uploaded TV sounds live in the `sounds/` folder next to `hub.py` (change it with `--sounds PATH`). It is not part of the tracker's files, so **copy it over when you unzip a new version** of the tracker. The demo shares the same folder, but which event plays which sound is saved with the race state, so set it on the real hub.

### Troubleshooting: another PC can't open the dashboard
1. On the hub PC, check that http://localhost:8765 works.
2. Run `allow_firewall.bat` on the hub PC.
3. Check the address. The hub prints every address it has at startup; `ipconfig` shows them too. Use the one of the adapter that is actually connected (Wi-Fi or Ethernet), not a VPN or "vEthernet" one.
4. From the other PC, in PowerShell: `Test-NetConnection 192.168.1.115 -Port 8765` (with your hub's address). `TcpTestSucceeded : True` means the network is fine. If even `ping` fails, the router probably isolates Wi-Fi clients (guest network or "AP isolation"); put both PCs on the main network.

## Playing online
Players don't have to be on the same network. One PC runs the hub in **online mode**, and every player joins with a **join link**. LAN mode (the default) stays exactly as before, with no key.

**What changes in online mode**
- Everything needs the **room key**: the dashboard, the TV, the phones, the API, the agents. Without it you get a "Room key" page.
- The hub prints a **join link** (`…/?key=abcd…`). Open it once in each browser: the key is remembered (a cookie) and taken out of the address bar, so you can share the address without the key.
- Agents on the hub's own network still join on their own: the LAN beacon carries the key. So a night can mix LAN and remote players.
- The key is saved in `hub_state.json`, so restarting the hub keeps the same join link. `python hub.py --online --new-key` makes a new key: the old link stops working, and open screens show the key page.

**The host (easiest: a Cloudflare tunnel)**
1. Once, on the hub PC only, install Cloudflare's free tunnel program: `winget install Cloudflare.cloudflared`. No account is needed, nothing to set up on the router, and the traffic is encrypted (HTTPS).
2. Double-click **`start_hub_online.bat`** (or `python hub.py --online`). The hub opens a tunnel and prints:
   - the **join link for everyone** (`https://….trycloudflare.com/?key=…`) and the agent command,
   - a link for this network, and the room key.
3. Send the join link to the players.

The tunnel's address **changes each time the hub starts** (and if the tunnel drops, the hub opens a new one and prints a **NEW join link**). Send the new link; agents offer to paste it, browsers just open it. Cloudflare presents these free tunnels as meant for testing, with no uptime guarantee. They worked well in our tests (live updates, phones, agents), but if one misbehaves on the night, the other ways below work too.

**Other ways to reach the hub** (give the address with `--public-url`; no tunnel is opened then):
- **Tailscale** (free, every player installs it and joins the host's network): `python hub.py --online --public-url http://100.101.102.103:8765` with the hub PC's Tailscale address. Stable address, encrypted by Tailscale.
- **Port forwarding** of TCP 8765 on the host's router to the hub PC: `--public-url http://<public IP>:8765`. No extra software, but the traffic (including the key) is **not encrypted**: prefer the other ways.

Without cloudflared and without `--public-url`, online mode still works for this network only (the hub says how to fix that).

**Each remote player**
- Run the agent with the link: `poe-agent.exe --join "https://…/?key=…"` (or `python agent.py --join …`). On a first run without options, the agent also asks for the link (press Enter to look for a hub on the LAN instead). The link is saved in `agent_config.json`.
- Open the same link in a browser for the dashboard.
- If the hub can't be reached for 30 seconds, the agent offers to paste a new link (useful when the host restarts a tunnel and gets a new address). Events from the meantime are kept and sent when it reconnects.

**Try it at home:** `python demo.py --online` runs the demo in online mode and prints the join link.

## Path of Exile 2
The game is a **race setting** (gear → Race → Game): Path of Exile or Path of Exile 2. Everything follows it: the act columns, the lanes, the splits, the zones, the endgame, the leveling guide's pages. Changing it changes every screen; start a new race after (Race ▾ → Reset).

- **Acts.** Path of Exile 2 has six acts since 1.0 (December 11, 2026). The last column is the campaign time (the time the endgame was reached). Characters from Early Access logs (Acts 1–4 and the Interludes) aren't supported any more: their endgame split stays empty.
- **New character:** back in **the Riverbank** (`G1_1`) after progressing.
- **Endgame:** the first **map or boss arena** counts as "finished the campaign" (not a hideout: one can be claimed in Act 4). Waystone tiers come from the area level (T1 = 65 … T16 = 80). Pinnacle arenas (the Burning Monolith, the Citadels, …) are boss fights; Expedition and Abyss side areas show on the map run. The villages and castles of the 1.0 league, Conquerors of Wraeclast, count as league time, including during the campaign.
- **Mixed games.** An agent reading the other game's log is shown with a warning on its card, but isn't raced (no lane, splits, takeovers or sounds). Run it with `--game poe2` (or `poe1`), or change the race's game.
- **Classes** come from the log (Witch, Monk, Huntress, Duelist, Shadow…): nothing to set.

### After a game patch: refresh the data
The data files are from version 1.0.1. A campaign zone added later is still followed: its area id says its act (`G5_…` = Act 5), so lanes, splits and the guide work, with "Act 5 area" as the zone name. To get the real names of new zones, maps and league areas:

1. Wait until the data export has the new version: https://github.com/repoe-fork/poe2 (commits named "Export …").
2. On the hub PC, with internet: `py tools/build_poe2_data.py`. It rewrites `zones_poe2.json` and `endgame_poe2.json`, and prints the acts it found.
3. **Copy those two files to every player PC** (next to `agent.py`): the agents read the zones, not the hub. Restart the hub and the agents.

If the export is late, everything still works with the id-based fallback; refresh later and restart.

## Endgame

The **Endgame** section appears as soon as someone finishes Act 10. When at least half the group is mapping, it moves above the campaign track.

| column | meaning |
|---|---|
| Now | current map with tier and run time, boss fight, league content (Delve, Heist, Sanctum…), or hideout |
| Maps / Avg / Maps/h | finished map runs, average time inside a map, runs per hour since the first map |
| Best | highest map tier run (T1 = area level 68 … T16 = 83, T17 = 84) |
| ☠ maps | deaths inside maps |
| Bosses | boss attempts and the last boss (Sirus, Shaper, Maven, Exarch, Eater, Uber versions, Guardians, Breachlords…). Hover for the full list. |
| Time split | time in maps / boss fights / league content / hideout+towns. Hover for details, e.g. "Delve 12:30". |
| Last runs | the last 8 maps with tier and duration (☠ = died in it). Hover for mechanics seen. |

How a **map run** is counted: one map instance (same area and seed). Portalling to the hideout and back continues the same run. Vaal side areas count toward the map they were opened from. Run time only counts time spent inside the map, not in the hideout.

**Map mechanics** (Bestiary, Incursion, Betrayal, Blight, Delirium, Expedition, Ultimatum…) are detected from NPC dialogue lines the game writes to the log. The speaker list is in `mechanics.json`. It is best effort, so edit it if a name doesn't match your log.

The **Levels** tab in the splits panel shows when each player reached L70, L75 … L100.

## What is tracked (from Client.txt)

| log line | used for |
|---|---|
| `Generating level N area "1_2_3" with seed S` | exact zone, act, area level, instance seed (for the same-instance badge) |
| `: Name (Class) is now level N` | character, class/ascendancy, level |
| `: Name has been slain.` | deaths |
| `: You have entered X.` | readable name for areas missing from the data |
| `Einhar, Beastmaster: …` (NPC dialogue) | mechanics present in the current map |
| `Connecting to instance server at …` | stored, for future use |

The position is shown at **zone level**, which is more precise than "closest waypoint". The card also shows the last waypoint zone visited.

**Localised clients:** zones are identified by internal IDs, so they work in any language. Deaths, AFK and league mechanics are read from the **English and French** clients (a few French mechanic names are missing: add them to `mechanics.json` / `mechanics_poe2.json`). In other languages, level-ups still work, but deaths and AFK aren't seen.

## Building a single .exe for players without Python

**Easiest:** download `poe-agent.exe` from the [latest release](https://github.com/Cleitaro/poe-lan-tracker/releases/latest). It is built automatically for every version tag. Each release also has a zip of the whole tracker.

To build it yourself, run `build_agent_exe.bat` on a Windows machine. It produces `dist\poe-agent.exe` (with the zone data of both games bundled). Give that file to the other players. After a PoE 2 data refresh, rebuild it.

## Highlights and TV moments (hub)
The hub decides what's worth attention, so every screen agrees:
- **Highlights** in the event feed: deaths, boss fights, the first player to reach each act, campaign finished, and levels 90 / 95 / 100.
- **Partied players** reaching an act within 90 s of each other become one event: "Kolby & Mira reached Act 7 together".
- **Takeover moments** for the TV, each switchable in the settings:
  - boss fight started
  - death in a boss fight
  - death in a map of tier N or higher (default T14)
  - first to finish each act
  - level milestones
  - campaign finished
  - every death (off by default)

  Events that arrive more than 2 minutes late (after an agent reconnects) never take over the screen.
- **Race summary**:
  - lane position (the furthest zone reached, so going back to town doesn't move you backwards)
  - ranking
  - time and gap to the fastest for every finished act (A1–A10) and at levels 70 → 100
  - tonight's records: first to endgame, most maps, fewest and most deaths, fastest average map

Settings are saved on the hub (`GET`/`POST /api/settings`) and pushed to every screen. Change them from the desktop dashboard's gear (**TV & race settings**).

## TV view (`/tv`)
Open it on the PC or stick plugged into the TV and **click once for full screen**. The mouse cursor hides after 3 s.
- **Scenes rotate**: The Race → World map (Path of Exile 2) → Endgame → The Night so far by default. The map stays 20 s per act with players, the others 40 / 30 / 20 s. Change the order, the durations and which scenes play in the desktop's **TV & race settings**. The line under each scene name in the header shows where the rotation is.
- **Skip empty scenes**: no World map scene without an online player in the campaign, no Endgame scene until someone maps, no Night scene before the first act split.
- **The Race**: one lane per player (up to 6), ranked, with zone, gap at their last act, level and deaths.
- **Endgame**:
  - 1–2 mappers: big cards with the current map, stats, last 8 maps and time split
  - 3–4 mappers: compact cards
  - 5–6 mappers: three per row

  Players still in the campaign are listed underneath.
- **World map**: the map of the `/map` page, once through every act with an online player. Events show as **banners** above the map instead of takeovers, with the same sounds, and the scene waits for the last banner before it ends.
- **The Night so far**: act splits with gaps, and tonight's records.
- **Latest** ticker at the bottom: the last highlights (3 by default, 0 hides it).
- **Takeovers** fill the screen for 10 s (configurable), then the rotation resumes where it paused. The World map scene has banners instead.
  - A follow-up about the same story (dying in the boss fight on screen) updates it instead of queueing a new one.
  - At most 3 wait in line: firsts, campaign finishes and levels go before deaths.
  - A TV opened later doesn't replay old ones.

Every scene fits 1920×1080 at any screen size: the page scales a fixed 1920×1080 picture to the screen.

## Sounds
The TV plays a sound when something happens to anyone. Other screens stay silent until someone turns their sound on (see **Sounds on your own screen** below).

On the TV:

- **Enable sound once.** Browsers keep a page silent until it has been clicked, so the TV shows **Click anywhere to enable sound** until then. The same click also switches to full screen.
- **Per TV:** move the mouse to show the speaker button (mute) and a volume slider, bottom right. Saved in that browser.
- **Takeovers and sounds stay together.** A sound for an event with a takeover plays when the takeover appears, which can be a few seconds later if moments are queued. Other sounds play right away.
- **One sound at a time.** A more important sound (campaign finished, new record, first to finish an act…) cuts a less important one. A less important one arriving within 2 s of the current one is dropped. The same event sounds at most once every 3 s (set in the settings), so five quick level-ups make one sound.
- **Only live events.** Replaying an old log, an agent reconnecting with late events, or opening the TV never plays anything.

### Sounds on your own screen
For players without the TV in the room (online mode), but it works on the LAN too. Click the **speaker button** at the top of the dashboard, a player page, the leveling guide or the phone pages, then turn on **Play sounds on this screen**.

- **Off by default**, and saved in that browser with its own volume. It is separate from the TV's.
- You hear **everyone's events**, like the TV, or only one player's: choose it under **Whose events**. An event shared with that player (an act finished together) and the race start still play. A sound that comes with a takeover plays right away, since nothing on your screen waits for it.
- **After opening or reloading a page**, the button may say **Click to enable sound**: click anywhere on the page once.
- **Several tabs open?** Only one plays. A TV view in the same browser goes first, then the tab opened first.
- **On a phone** it works while the page is open and the screen is on. On an iPhone, set the volume with the side buttons.

### A player's own sounds
On a player's page (click their name), **Sounds → Change**: choose what every screen plays when something happens to that player. Each event starts on everyone's sound; pick another one, upload yours, or **No sound**. **Use everyone's** puts them all back.

- **Their own sound wins**, even over a more specific one of everyone's: with only "Death" set, their death in a boss fight plays it too.
- **No sound** silences that event and the less specific ones it would fall back to. Everyone's more specific sounds still play: with "No sound" on "Death", a death in a boss fight keeps everyone's sound.
- An act finished together and the race start always use everyone's sounds.
- The "at most once every 3 s" limit counts each player's own sounds separately.
- Saved on the hub under the player's name, for both games: a restart or a race reset keeps them. They are in the hub's state file, like the settings. Anyone who can open the dashboard can change them.
- If a sound is deleted from the library, the player's events that used it go back to everyone's sound.

### Choosing everyone's sounds

Set it up in **TV & race settings → Sounds** (desktop gear):
- **Quiet mode** silences every screen at once.
- **Events**, each with a sound (none, built-in or yours), a ▶ preview, a volume and **Voice**, which also reads the event out loud with the browser's voice ("Kolby died fighting The Maven"):

  | Group | Event | Default |
  |---|---|---|
  | Campaign | First / fastest to finish an act | Chime |
  | | New record on an act (personal clocks) | Record |
  | | Finished an act together | Chime |
  | | Act finished (anyone) | off |
  | | Campaign finished first | Fanfare |
  | | Campaign finished (2nd and after) | Fanfare |
  | Levels | Milestone level (the takeover levels) | Level up |
  | | Any level-up | off |
  | Deaths | Death in a boss fight | Doom |
  | | Death in a high-tier map (the takeover tier) | Toll |
  | | Any other death | Thud |
  | Endgame | Uber boss fight started | off (the boss sound plays) |
  | | Boss fight started | Gong |
  | | Map started from tier N (default 16) | off |
  | Race | New character started | off |
  | | Player connected / disconnected | off |
  | | Race started / reset | Start |

  When an event matches several lines (a death in a boss fight is also a death), only the most specific one **with a sound** plays, so silencing "Death in a boss fight" makes those deaths use the plain death sound.
- **Library.** Upload (button, or drop files on the Sounds tab), play, rename, delete. You can also choose **Upload new…** in an event's list. Library changes are saved on the hub right away; the event choices are saved with **Save**. Deleting a sound that is in use asks first, and those events go silent.
  - MP3, WAV or M4A. OGG is accepted but may not play in Safari on a Mac or iPhone.
  - Up to 2 MB per sound, 50 sounds and 30 MB in total. A sound longer than 10 s is cut at 10 s (the library flags it).
  - You can also copy files into the `sounds/` folder and click **Rescan folder**. Files that can't be used are listed with the reason.

The ten built-in sounds in `static/sounds/` are generated by `tools/build_sounds.py` (plain synthesis, no licence needed).

API: `GET /api/sounds`, `POST /api/sounds` (multipart `file`, optional `name`), `POST /api/sounds/rescan`, `POST /api/sounds/<id>` (`{"name"}`), `DELETE /api/sounds/<id>`, files at `/sounds/<id>`; a player's own sounds: `POST /api/players/<name>/sounds` (`{"events": {key: {sound, vol, tts}}}`, replaces the previous ones).

## Phone
Open the hub's address on a phone (on an iPhone, Safari works directly; for other browsers on a Mac or iPhone, allow **Local Network** in the system privacy settings). Screens up to 700 px wide get:
- **Four tabs** at the bottom, each with its own address (Back and refresh work):
  - **Players** (`/`): one row per player, plus a banner for a boss fight in progress or the latest highlight
  - **Race** (`/race`): acts from END down to A1, with each player at their act
  - **Endgame** (`/endgame`): one card per mapper, with the last 8 maps
  - **Events** (`/events`): Highlights / All
- **Player page** (`/player/<name>`, also on desktop):
  - followed character with **Change**
  - where they are now
  - race position, gap and deaths
  - endgame stats
  - act and level splits
  - recent events
- **Character picker** as a bottom sheet.

## Desktop dashboard
- **Header**:
  - race clock
  - **Race** menu: Start race now, Auto start, Reset race
  - **World map** (Path of Exile 2 races)
  - **Open TV view**
  - the gear for TV & race settings
- **Player cards**: level, followed character (click it to change, see below), where they are, deaths, partied with / last waypoint. A conflict between two cards is outlined in orange with a warning.
- **Campaign race**: one lane per player, ranked, with their zone and gap to the fastest at their last act. Players who finished the campaign sit at END with their campaign time.
- **Events**: Highlights (deaths, boss fights, act firsts, campaign finished, milestone levels) or All.
- **Endgame**: one row per mapper. **Details** opens the last 8 maps as bars (taller = slower, red = died) and the time split.
- **Splits**: Acts (time each act was finished, A1–A10) or Levels 70–100, time from race start and gap to the fastest.

The page only redraws the parts that changed, and never while a mouse button is held, so clicks and typing aren't lost while data streams in. **Reset** starts a new race from now: clock, splits, firsts and history start over.

Run the tests with `python -m unittest discover -s tests`.

## Leveling guide
A page per act with 2–3 pictures (passive tree, gem links…) that switches by itself when the character reaches the next act. Put it on a second monitor or a phone next to the game.

**Make a guide:** dashboard → **Guides** (or `/guide/edit`), from any desktop.
- Pick a player on the left. Someone not connected yet can be added by name; use the same name as their agent.
- **Builds:** each player can have up to 10 (e.g. a league starter and a backup). The first picture you add makes one. Then:
  - **New build**: empty, or **Start from** any build on the hub, yours or a friend's. The copy is yours to change; the original stays as it is.
  - **Build** menu: which build you're editing (★ = the one the viewer shows). **Build name** renames it.
  - **Follow this build**: the viewer shows this one. It can also be switched from the viewer and from the player page; every screen follows the change.
  - **Export** saves the build as a `.zip` (its pictures included). **Import…** (or dropping a `.zip` on the page) adds one to the selected player. Use it to share a guide before the LAN, or to take one home. Up to 60 MB.
  - **Delete build** (click twice).
- Pick an act tab, then add pictures:
  - paste a screenshot with **Ctrl+V** (Win+Shift+S, then Ctrl+V)
  - drop files on the page, or click **Upload…**

  PNG, JPG, WebP or GIF, up to 5 MB each, 6 per act, 200 MB in total.
- Type a caption under each picture ("Passive tree (level 24)"). It is saved when you press Enter or leave the field.
- ◀ ▶ reorder the pictures; 🗑 deletes one (click twice). **The first picture gets the biggest spot** in the viewer, so put the tree first.
- Everything is saved on the hub right away, and open viewers update within a second.

**Follow it:** `/guide` on the second monitor or phone, then pick the player. The browser remembers the choice, so next time `/guide` opens straight on it. The player cards and the player page also have a **Guide** link.
- It follows the **furthest act the character has reached**, so a quick trip back to an earlier town doesn't flip the page. A new character starts back at Act 1.
- An act without pictures shows the last act before it that has some, with a note.
- Click an act number, ◀ ▶, or the arrow keys to look at other acts. **Back to Act N** (or Esc) follows again; reaching a new act also follows again.
- Click a picture to zoom; click or Esc to close.
- After the campaign it keeps the last act's page.
- **Each build is for one game** (PoE 1: Acts 1–10; PoE 2: Acts 1–6). A new build is for the race's game; **New build → Game** picks another. A copy, an export and an import keep the game. Guides made before PoE 2 support are PoE 1 builds.
- A player with several builds gets a menu next to their name to switch builds.

The guides are saved in the `guides/` folder next to `hub.py` (`builds.json` plus the pictures in `img/`; change it with `--guides PATH`). Like `sounds/`, copy it over when you unzip a new version of the tracker.

## World map (`/map`)
Where everyone is, on the game's own maps (Path of Exile 2, Acts 1–6). Open it from the dashboard's **World map** button, or the link on the phone's Players tab. It works with the agents already on the player PCs.

- The **waypoint of a player's zone lights up** in their colour, with their name, level and zone. Players at the same waypoint share it, each with a part of the ring; a link between two names means they are partied.
- It shows each act with an online player in turn, 20 seconds each (gear → **World map**). **Click an act number**, or a player in the strip below, to stay on that act; **Auto** goes on with the rotation.
- **Dimmed** = not there right now: in a hideout, a trial or a zone without an icon (the marker stays at their last place, with the real place name under it), or offline.
- A **death** shows a skull at the player's waypoint for a few seconds.
- **Banners** above the map (at the bottom on a phone) tell what just happened: deaths, finished acts, records, boss fights, milestone levels and finished campaigns. One at a time, 6 seconds each, or 3 while others wait. If the player is on the map shown, their waypoint pulses; the page doesn't jump to another act. They don't depend on the takeover switches; turn them all off with gear → World map → **Show events on the map**.
- Players who finished the campaign are listed under **Beyond the campaign**. When everyone online is there, the last act stays on screen.
- With nobody online, it keeps the act last played.
- It has the speaker button of the other pages (see Sounds on your own screen).

The game's log only gives the zone, so a marker is on the zone's waypoint, not at the exact spot inside it.

## World map editor
For the world map page: one picture per act, and where each zone is on it. The pictures and pins are part of the tracker (`static/maps/`), so this is done once, not by each group.

1. Start the hub with `py hub.py --edit-maps` (Mac: `python3`) and open `/map/edit`. Without that option the page is read-only, so nobody moves a pin during a race.
2. Pick an act and add its map: paste a screenshot (Ctrl+V), drop it, or choose a file. Keep **only the map**, without the game's top and bottom bars, and with nothing hovered. Use the same area for every act: **3310 × 1534** is the shape the screens show. It is saved as a JPEG, at most 2560 px wide.
3. **Framing**: only needed if a picture has another shape. Drag and resize the frame so it leaves the game's interface out; the screens will show what is inside.
4. Click the map to place the selected zone; the next missing one is then selected. Drag a pin to move it, or use the arrow keys (Shift = bigger steps). **Not on the map** is for zones without an icon. Trials and the abyss areas of Act 2 are optional.

Every change is saved right away. **Replace picture** keeps the pins, so take the new screenshot the same way. Commit `static/maps/` when you're done.

## Solo mode (playing at home)
Double-click **`start_solo.bat`**. It starts a hub and the agent on this PC and opens the guide (`http://localhost:8765/guide`). The tracker works too (dashboard at `http://localhost:8765`).
- The race data goes to `solo_state.json`, so home sessions never mix with the LAN race.
- **Take your guide home:** **Export** it on the LAN hub and **Import** it on your PC (or copy the whole `guides/` folder). The player name is the key, and your agent already remembers yours.
- The agent's `--solo` option connects to this PC for this run only: the LAN hub address saved in `agent_config.json` is kept.
- Don't run it on the PC that hosts the LAN hub while the LAN hub is running (same port).

## Players' colours and shapes
The hub gives each player a colour **and** a shape (circle, diamond, triangle, square, hexagon, star), in the order they first connect. They stay the same across restarts. From a 7th player on, colours repeat with a different shape. **Reset** on the dashboard frees the slots of offline players.

## Files
- `agent.py`: log tailer and hub client (one per player)
- `logparse.py`: Client.txt parser and player state
- `hub.py`: server, websockets, LAN beacon, persistence
- `access.py`: online mode (room key, join links, the key check on every page and API)
- `tunnel.py`: online mode's Cloudflare quick tunnel (finds and runs `cloudflared`, restarts it)
- `start_hub_online.bat`: the hub in online mode
- `static/app/`: the dashboard (`index.html`, `css/`, `js/` with one file per view), no build step
- `static/fonts/`: Inter and Cinzel (SIL Open Font License, see the OFL files), served by the hub so no internet is needed
- `games.py`: what differs between Path of Exile 1 and 2 (acts, first zone, endgame rules, map tiers, data files, log paths); `zones.py` keeps the old PoE 1 helpers
- `zones_poe2.json`, `endgame_poe2.json`, `mechanics_poe2.json`: Path of Exile 2 data, generated by `tools/build_poe2_data.py` from the [repoe-fork/poe2](https://github.com/repoe-fork/poe2) export (`mechanics_poe2.json` is hand-written)
- `zones.json`: PoE 1 campaign zone data (generated by `tools/build_zones.py` from [exile-leveling](https://github.com/HeartofPhos/exile-leveling)'s `areas.json`)
- `endgame.json`: every non-campaign area (maps, boss arenas, league areas, hideouts), generated by `tools/build_endgame.py` from [RePoE](https://github.com/repoe-fork/repoe-fork.github.io)'s `world_areas.json`. Re-run it after a new league adds areas. Unknown `Map…` areas are still treated as maps.
- `mechanics.json`: NPC speaker → map mechanic
- `settings.py`: TV & race settings (defaults and validation)
- `moments.py`: highlights, firsts per act, merged party events, TV takeovers, which events get a banner on the map
- `sounds.py`: race sounds (event catalogue, which event plays which sound, sound library)
- `guides.py`: leveling guides (one build per player, pictures per act, stored in `guides/`)
- `worldmap.py`, `static/maps/`: world map pictures and zone pins (made with `/map/edit`), and where each player is on them
- `start_solo.bat`: solo mode (hub + agent on one PC)
- `static/sounds/`: built-in sounds (generated by `tools/build_sounds.py`); uploaded ones go to `sounds/`
- `race.py`: race summary (lanes, ranking, splits and gaps, records)
- `tests/`: unit tests and a hub test over real WebSockets
- `simulator.py`, `demo.py`: fake log generator and local demo

## Ideas for v2
- Minimap screen-capture tiles (opt-in, like streaming)
- Boss kill detection (the log shows when you enter an arena, not when the boss dies)
- XP % and gear via the official character API (low-frequency polling; all players share one public IP for the rate limit)
- Leveling guide: pages within an act (from a level or zone); Path of Building import; an always-on-top window over the game
