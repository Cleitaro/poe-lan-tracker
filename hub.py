"""PoE LAN Tracker hub.

Run on one machine on the LAN (a player's PC, a laptop, a Raspberry Pi on the TV):
    python hub.py [--port 8765]

Then open http://<this-machine-ip>:8765 in any browser (/tv on the TV).
Agents find the hub automatically through a UDP broadcast beacon.

Online mode (players on other networks): python hub.py --online
Everything then needs the room key; the hub prints the join link to share. Without
--public-url, it opens a Cloudflare quick tunnel if cloudflared is installed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import re
import socket
import time
from pathlib import Path

from aiohttp import WSMsgType, web

import access
import race as race_mod
import games
import guides as guides_mod
import settings as settings_mod
import sounds as sounds_mod
import tunnel as tunnel_mod
import worldmap as worldmap_mod
from moments import MAX_MOMENT_AGE, RaceRules

BEACON_PORT = 8766
APP_ID = "poe-lan-tracker"
BASE = Path(__file__).resolve().parent
MAX_EVENTS = 200
VIEW_BACKLOG = 300     # messages waiting for one screen; more = it's stuck: drop it (it reconnects)
SEND_TIMEOUT = 10      # s for one message to one screen or agent
SETTLE = 2             # s without news about a character name before deciding whose it is
PARTNER_MEMORY = 180   # s: "was partied with" still counts this long after leaving the instance
# Player identity: a colour AND a shape, so players are never told apart by colour alone.
# The dashboard draws each sigil name (static/app/js/sigils.js).
COLORS = ["#e2b45a", "#5fb3d9", "#e0675f", "#7fc97f", "#b48ae0", "#e58fc0"]
SIGILS = ["circle", "diamond", "triangle", "square", "hexagon", "star"]


def identity(slot: int) -> dict:
    """Slot 0..5: one colour + one shape each; from 7 players on, combinations shift."""
    return {"slot": slot,
            "color": COLORS[slot % len(COLORS)],
            "sigil": SIGILS[(slot + slot // len(SIGILS)) % len(SIGILS)]}

log = logging.getLogger("hub")


def lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no packet is sent
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def all_ips() -> list[str]:
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    return [i[4][0] for i in infos if not i[4][0].startswith("127.")]


class Hub:
    def __init__(self, port: int, state_file: Path, sounds_dir: Path | None = None,
                 guides_dir: Path | None = None, maps_dir: Path | None = None, edit_maps: bool = False):
        self.port = port
        self.state_file = state_file
        self.library = sounds_mod.Library(sounds_dir or state_file.parent / "sounds")
        self.guides = guides_mod.Guides(guides_dir or state_file.parent / "guides")
        self.maps = worldmap_mod.WorldMaps(maps_dir or BASE / "static" / "maps", edit_maps)
        self.players: dict[str, dict] = {}   # player name -> record
        self.events: list[dict] = []
        # mode auto: the clock starts when the first player enters Act 1 (after `since`);
        # manual: at `start`. `since` = last reset: anything earlier is ignored.
        self.race = {"mode": "auto", "start": None, "since": None}
        self.settings = settings_mod.clean(None)
        self.player_sounds: dict[str, dict] = {}   # player name -> own sound choices (sounds.clean_own)
        self.rules = RaceRules()
        self.summary: dict = {}
        self._summary_json = ""
        self.views: dict[web.WebSocketResponse, asyncio.Queue] = {}   # screen -> messages to send
        self.key: str | None = None          # online mode: the room key (None = LAN mode, all open)
        self.saved_key: str | None = None    # kept in the state file, so a restart keeps the join link
        self.public_url: str | None = None   # online mode: the address players outside the LAN use
        self.agent_ws: dict[str, web.WebSocketResponse] = {}
        self.sent_excl: dict[str, list[str]] = {}
        self.names: dict[str, dict] = {}     # character name -> {counts, since, owner, tied}
        self.clock = time.monotonic
        self._decide_timer: asyncio.TimerHandle | None = None
        self._dirty = False
        self._load()

    # ---------------------------------------------------------------- persistence
    def _load(self) -> None:
        if not self.state_file.exists():
            return
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            self.saved_key = data.get("key")
            self.players = data.get("players", {})
            for p in self.players.values():
                p["online"] = False
            self.events = data.get("events", [])
            self.race = {**self.race, **data.get("race", {})}
            self.settings = settings_mod.clean(data.get("settings"), self.library.ids())
            own = {n: sounds_mod.clean_own(v, self.library.ids())
                   for n, v in (data.get("player_sounds") or {}).items()}
            self.player_sounds = {n: v for n, v in own.items() if v}
            self.rules = RaceRules(data.get("rules"))
            for name, p in self.players.items():
                if "sigil" not in p or "slot" not in p:   # state saved by an older version
                    p.update(identity(self._free_slot(exclude=name)))
                self.maps.place(p)
        except Exception as e:  # noqa: BLE001
            log.warning("could not load %s: %s", self.state_file, e)

    def _free_slot(self, exclude: str | None = None) -> int:
        used = {p.get("slot") for n, p in self.players.items() if n != exclude}
        slot = 0
        while slot in used:
            slot += 1
        return slot

    def save(self) -> None:
        self._dirty = False
        data = {"players": self.players, "events": self.events, "race": self.race,
                "settings": self.settings, "player_sounds": self.player_sounds, "rules": self.rules.to_json()}
        if self.saved_key:
            data["key"] = self.saved_key
        self.state_file.write_text(json.dumps(data), encoding="utf-8")

    def go_online(self, public_url: str | None = None, new_key: bool = False) -> str:
        """Online mode: the saved room key (a new one the first time, or when asked)."""
        if new_key or not self.saved_key:
            self.saved_key = access.new_key()
            self.save()
        self.key = self.saved_key
        self.public_url = public_url.rstrip("/") if public_url else None
        return self.key

    async def saver(self) -> None:
        while True:
            await asyncio.sleep(5)
            if self._dirty:
                self.save()

    # ---------------------------------------------------------------- helpers
    @property
    def game(self) -> games.Game:
        """The game this race is played in (a race setting)."""
        return games.get(self.settings.get("game"))

    def racers(self) -> dict:
        """Players whose agent reads this race's game (others are flagged on the dashboard)."""
        gid = self.game.id
        return {n: r for n, r in self.players.items()
                if not r.get("state") or (r["state"].get("game") or "poe1") == gid}

    def race_start(self) -> float | None:
        if self.race["mode"] == "manual":
            return self.race["start"]
        since = self.race.get("since") or 0
        starts = [p["state"]["act_reached"].get("1") for p in self.racers().values()
                  if p.get("state")]
        starts = [s for s in starts if s and s >= since]
        return min(starts) if starts else None

    def ignore_before(self) -> float | None:
        """Splits older than this belong to a previous race (before a reset or a manual start)."""
        if self.race["mode"] == "manual":
            return self.race["start"]
        return self.race.get("since")

    async def update_summary(self) -> None:
        game, racers = self.game, self.racers()
        for rec in racers.values():
            race_mod.update_furthest(rec, game)
        summary = race_mod.summary(racers, self.race_start(), game.zone_counts(),
                                   self.ignore_before(), self.settings["clock"], game=game)
        data = json.dumps(summary, sort_keys=True)
        if data != self._summary_json:
            self._summary_json, self.summary = data, summary
            await self.broadcast({"type": "summary", "summary": summary})

    def race_payload(self) -> dict:
        return {**self.race, "effective_start": self.race_start()}

    async def broadcast(self, msg: dict) -> None:
        """Queue `msg` for every screen. Each screen has its own sender, so a slow phone on
        a bad connection never holds up the TV; one that falls too far behind is dropped
        (it reconnects and gets everything again)."""
        data = json.dumps(msg)
        for ws, queue in list(self.views.items()):
            try:
                queue.put_nowait(data)
            except asyncio.QueueFull:
                log.info("a screen fell behind: dropped (it will reconnect)")
                self.views.pop(ws, None)
                asyncio.ensure_future(ws.close())

    @staticmethod
    async def _sender(ws: web.WebSocketResponse, queue: asyncio.Queue) -> None:
        while True:
            data = await queue.get()
            try:
                await asyncio.wait_for(ws.send_str(data), SEND_TIMEOUT)
            except Exception:  # noqa: BLE001  (gone or stuck: the screen reconnects)
                await ws.close()
                return

    @staticmethod
    async def to_agent(ws: web.WebSocketResponse, msg: dict) -> bool:
        """Send to an agent without letting a bad connection stall the hub."""
        try:
            await asyncio.wait_for(ws.send_json(msg), SEND_TIMEOUT)
            return True
        except Exception:  # noqa: BLE001
            return False

    async def play(self, keys: list[str], ev: dict, moments: list[dict] | None = None) -> None:
        """Ask the TV to play the sound for the first of `keys` that has one.

        Only for live events. With a new takeover for the same event, the sound rides on
        it, so the TV plays it when the takeover appears (the queue can delay it).
        """
        if not keys or time.time() - ev.get("ts", time.time()) > MAX_MOMENT_AGE:
            return
        players = [p for p in ev.get("players") or [ev.get("player")] if p]
        own = self.player_sounds.get(players[0]) if len(players) == 1 else None
        snd = sounds_mod.pick(keys, ev, self.settings, own)
        if not snd:
            return
        snd["players"] = players      # empty: about everyone (race start)
        if moments:
            moments[0]["sound"] = snd
        else:
            await self.broadcast({"type": "sound", "sound": snd})

    def full_payload(self) -> dict:
        return {
            "type": "full",
            "server_time": time.time(),
            "players": list(self.players.values()),
            "events": self.events[-MAX_EVENTS:],
            "race": self.race_payload(),
            "settings": self.settings,
            "player_sounds": self.player_sounds,
            "summary": self.summary,
            "game": self.game.profile(),
            "games": [g.profile() for g in games.GAMES.values()],
            "layout": self.game.layout,
            "library": self.library.listing(),
            "guides": self.guides.listing(),
            "hub_url": self.public_url or f"http://{lan_ip()}:{self.port}",
        }

    TS_KEYS = {"entered_at", "started", "stint_start", "first_map_at", "last_log_at", "start", "last_ts"}
    TS_MAPS = {"act_reached", "level_reached"}

    @classmethod
    def _shift(cls, state: dict, skew: float) -> dict:
        """Convert agent-clock timestamps to hub clock."""
        if not skew:
            return state

        def walk(o):
            if isinstance(o, dict):
                out = {}
                for k, v in o.items():
                    if k in cls.TS_KEYS and isinstance(v, (int, float)):
                        out[k] = v + skew
                    elif k in cls.TS_MAPS and isinstance(v, dict):
                        out[k] = {kk: vv + skew for kk, vv in v.items()}
                    else:
                        out[k] = walk(v)
                return out
            if isinstance(o, list):
                return [walk(x) for x in o]
            return o

        return walk(state)

    def _together(self) -> dict[str, list[str]]:
        """Players in the same non-town instance (same area id + seed)."""
        groups: dict[tuple, list[str]] = {}
        for name, p in self.players.items():
            z = (p.get("state") or {}).get("zone")
            if p.get("online") and z and not z.get("town") and z.get("seed", 1) > 1:
                groups.setdefault((z["id"], z["seed"]), []).append(name)
        out = {}
        for members in groups.values():
            if len(members) > 1:
                for m in members:
                    out[m] = [x for x in members if x != m]
        return out

    # ---------------------------------------------------------------- characters
    async def resolve_characters(self) -> list[str]:
        """Decide which PC owns each character name seen in the logs.

        A name belongs to the agent that set it manually, else to the agent whose log has
        the most recent level-ups for it (your own character levels in your log every
        time; a teammate's only shows up while grouped). Other agents are told to ignore it.

        Partied players see the same level-up on two PCs, which report it a moment apart: a
        name's owner is only decided again once its counts have been still for SETTLE
        seconds, else the first PC to report would win it. Equal scores after that: the PC
        whose own character isn't known yet gets it, if there is only one. Otherwise nobody
        does, and the cards ask for someone to pick (conflict).
        """
        now = self.clock()
        cands: dict[str, list] = {}
        for pname, rec in self.players.items():
            st = rec.get("state") or {}
            if not rec.get("online"):
                continue
            manual = st.get("character") if st.get("follow_mode") == "manual" else None
            seen = st.get("seen") or []
            for c in seen:
                if c["name"] == manual or c.get("total", 0):    # only seen dying: says nothing
                    score = (1 if c["name"] == manual else 0, c.get("recent", 0), c.get("total", 0))
                    cands.setdefault(c["name"], []).append((score, pname))
            if manual and not any(c["name"] == manual for c in seen):
                cands.setdefault(manual, []).append(((1, 0, 0), pname))

        self.names = {char: n for char, n in self.names.items() if char in cands}
        waits = []
        for char, lst in cands.items():
            lst.sort(reverse=True)
            n = self.names.setdefault(char, {"counts": None, "since": now, "owner": None, "tied": []})
            if n["counts"] != lst:
                n["counts"], n["since"] = lst, now
            # Partied PCs can log two level-ups in another order, so their recent counts (over
            # a window) differ a little: then the total decides.
            near = [(sc[2], p) for sc, p in lst if sc[0] == lst[0][0][0] and sc[1] >= lst[0][0][1] - 2]
            top = [p for total, p in near if total == max(near)[0]]
            left = n["since"] + SETTLE - now
            if left > 0 and not lst[0][0][0]:        # a manual choice needs no waiting
                waits.append(left)
                continue
            n["owner"], n["tied"] = (top[0], []) if len(top) == 1 else (None, top)
        owners = {char: n["owner"] for char, n in self.names.items() if n["owner"]}
        for char, n in self.names.items():
            free = [p for p in n["tied"] if p not in owners.values()]
            if len(free) == 1 and not n["counts"][0][0][0]:
                n["owner"], n["tied"] = free[0], []
                owners[char] = free[0]
        self._decide_in(min(waits) if waits else None)

        changed = []
        for pname, rec in self.players.items():
            follow = (rec.get("state") or {}).get("character")
            tied = self.names.get(follow, {}).get("tied") or []
            conflict = ({"character": follow, "with": [p for p in tied if p != pname]}
                        if pname in tied else None)
            if rec.get("conflict") != conflict:
                rec["conflict"] = conflict
                changed.append(pname)
            excl = sorted(c for c, o in owners.items() if o != pname)
            ws = self.agent_ws.get(pname)
            if ws is not None and self.sent_excl.get(pname) != excl:
                self.sent_excl[pname] = excl
                await self.to_agent(ws, {"type": "exclude", "names": excl})
        return changed

    def _decide_in(self, seconds: float | None) -> None:
        """Look at the names again when the ones still waiting have settled."""
        if self._decide_timer:
            self._decide_timer.cancel()
            self._decide_timer = None
        if seconds is not None:
            self._decide_timer = asyncio.get_running_loop().call_later(
                seconds + 0.01, lambda: asyncio.ensure_future(self.push_players([])))

    async def push_players(self, names: list[str] | None = None) -> None:
        for p in self.players.values():
            self.maps.place(p)
        together = self._together()
        if names is not None:
            for n in await self.resolve_characters():
                if n not in names:
                    names.append(n)
        now = time.time()
        for name, p in self.players.items():
            new = together.get(name, [])
            for other in new:   # remembered a while: an act change lands in a town, where
                p.setdefault("seen_with", {})[other] = now   # nobody counts as "together"
            if p.get("together") != new:
                p["together"] = new
                if names is not None and name not in names:
                    names.append(name)
        for name in (names if names is not None else list(self.players)):
            await self.broadcast({"type": "player", "player": self.players[name]})
        await self.broadcast({"type": "race", "race": self.race_payload()})
        await self.update_summary()

    # ---------------------------------------------------------------- handlers
    async def ws_agent(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=10)
        await ws.prepare(request)
        name = None
        skew = 0.0
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                data = json.loads(msg.data)
                if "sent_at" in data:
                    skew = time.time() - data["sent_at"]
                    if abs(skew) < 2:  # same clock within network jitter
                        skew = 0.0
                t = data.get("type")
                if t == "hello":
                    name = str(data["player"])[:32]
                    if name not in self.players:
                        self.players[name] = {"name": name, "state": None,
                                              **identity(self._free_slot())}
                    rec = self.players[name]
                    rec["online"] = True
                    rec["host"] = request.remote
                    self.agent_ws[name] = ws
                    self.sent_excl.pop(name, None)
                    await self.to_agent(ws, {"type": "clock", "cap": self.settings["clock"]["silence_min"] * 60})
                    log.info("agent connected: %s (%s)", name, request.remote)
                    await self.play(["player_join"], {"ts": time.time(), "player": name})
                    await self.push_players([name])
                elif t == "state" and name:
                    rec = self.players[name]
                    rec["state"] = self._shift(data["state"], skew)
                    rec["online"] = True
                    rec["seen_at"] = time.time()
                    self._dirty = True
                    await self.push_players([name])
                elif t == "event" and name:
                    await self.on_event(name, data["event"], skew)
        finally:
            if name and self.agent_ws.get(name) is ws:
                self.agent_ws.pop(name, None)
                self.sent_excl.pop(name, None)
            if name and name in self.players:
                self.players[name]["online"] = False
                log.info("agent disconnected: %s", name)
                await self.play(["player_leave"], {"ts": time.time(), "player": name})
                await self.push_players([name])
        return ws

    async def on_event(self, name: str, raw: dict, skew: float) -> None:
        rec = self.players[name]
        ev = {**raw, "color": rec["color"], "sigil": rec["sigil"]}
        ev["ts"] = ev.get("ts", time.time()) + skew
        if ev.get("kind") == "reset":
            rec["furthest"] = rec["map"] = None
        partners = {o for o, ts in (rec.get("seen_with") or {}).items()
                    if time.time() - ts < PARTNER_MEMORY} | set(rec.get("together") or [])
        since = self.ignore_before() or 0
        reached_before = {}
        if ev.get("kind") == "act":
            key = str(ev.get("act"))
            earliest = None
            for other, orec in self.players.items():
                ts = ((orec.get("state") or {}).get("act_reached") or {}).get(key)
                if other != name and ts and ts >= since - 5 and ts < ev["ts"] and (
                        earliest is None or ts < earliest[1]):
                    earliest = (other, ts)
            if earliest:
                reached_before[key] = earliest[0]
        personal = None
        clock = self.settings["clock"]
        if ev.get("kind") == "act" and clock["mode"] == "personal":
            # The player's own time at this act vs the best own time of everyone else.
            own = ev.get("t_active") if clock["pause_away"] else ev.get("t_wall")
            key = str(ev.get("act"))
            best, others = None, []
            for other, orec in self.players.items():
                ost = orec.get("state") or {}
                if other == name or (ost.get("act_reached") or {}).get(key, 0) < since - 5:
                    continue
                t = race_mod.personal_time(ost, "act_reached", key, clock["pause_away"])
                if t is not None:
                    others.append(t)
                    if best is None or t < best[1]:
                        best = (other, t)
            personal = {"own": own, "best": best, "others": others}
        first_new_moment = self.rules.next_moment
        game = self.game
        if name not in self.racers():          # another game than the race: in the feed, nothing more
            ev.update(player=name, players=[name], highlight=False, id=self.rules.next_event)
            self.rules.next_event += 1
            new, replaced, moments = ev, None, []
        else:
            new, replaced, moments = self.rules.process(ev, name, rec, self.events, self.settings,
                                                        partners=partners, reached_before=reached_before,
                                                        personal=personal, game=game)
        if (new or replaced) and name in self.racers():
            merged = new is None
            src = replaced if merged else new
            await self.play(sounds_mod.candidates(src, self.settings, merged, game.end), src,
                            [m for m in moments if m["id"] >= first_new_moment])
        if new:
            self.events.append(new)
            del self.events[:-MAX_EVENTS]
            await self.broadcast({"type": "event", "event": new})
        if replaced:
            await self.broadcast({"type": "event", "event": replaced, "replace": True})
        for m in moments:
            m["sec"] = self.settings["takeover"]["sec"]
            log.info("moment: %s %s", m["title"], ", ".join(m["players"]))
            await self.broadcast({"type": "moment", "moment": m})
        self._dirty = True

    async def ws_view(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        queue: asyncio.Queue = asyncio.Queue(VIEW_BACKLOG)
        queue.put_nowait(json.dumps(self.full_payload()))   # first, then every update after it
        self.views[ws] = queue
        sender = asyncio.create_task(self._sender(ws, queue))
        try:
            async for _ in ws:
                pass
        finally:
            self.views.pop(ws, None)
            sender.cancel()
        return ws

    async def api_race(self, request: web.Request) -> web.Response:
        body = await request.json()
        action = body.get("action")
        if action == "start":
            self.race = {"mode": "manual", "start": time.time(), "since": time.time()}
            self.rules.reset()
            await self.play(["race_start"], {"ts": time.time()})
        elif action == "auto":
            self.race = {**self.race, "mode": "auto", "start": None}
        elif action == "manual":
            # Stop auto-starting; keep the current clock (if it started) until "Start race now".
            self.race = {**self.race, "mode": "manual", "start": self.race_start()}
        elif action == "clear_events":
            self.events.clear()
            await self.broadcast(self.full_payload())
        elif action == "forget_offline":
            self.players = {k: v for k, v in self.players.items() if v.get("online")}
            await self.broadcast(self.full_payload())
        elif action == "reset_all":
            # New race from now on: clock, splits, firsts and history start over.
            self.players = {k: v for k, v in self.players.items() if v.get("online")}
            for rec in self.players.values():
                rec["furthest"] = None
            self.events.clear()
            self.rules.reset()
            self.race = {"mode": "auto", "start": None, "since": time.time()}
            self._summary_json = ""
            await self.update_summary()
            await self.broadcast(self.full_payload())
            await self.play(["race_start"], {"ts": time.time()})
        else:
            raise web.HTTPBadRequest(text="unknown action")
        self._dirty = True
        await self.broadcast({"type": "race", "race": self.race_payload()})
        await self.update_summary()
        return web.json_response(self.race_payload())

    async def api_settings_get(self, _request: web.Request) -> web.Response:
        return web.json_response(self.settings)

    async def api_settings_post(self, request: web.Request) -> web.Response:
        """Save TV & race settings; every screen gets them within a second."""
        try:
            body = await request.json()
        except ValueError:
            raise web.HTTPBadRequest(text="expected JSON")
        old_game = self.settings.get("game")
        self.settings = settings_mod.clean(body, self.library.ids())
        self._dirty = True
        await self.broadcast({"type": "settings", "settings": self.settings})
        if self.settings["game"] != old_game:   # another game: acts, zones and lanes change
            log.info("race game: %s", self.game.name)
            self._summary_json = ""
            await self.update_summary()
            await self.broadcast(self.full_payload())
        for ws in list(self.agent_ws.values()):   # personal clocks: silence threshold
            await self.to_agent(ws, {"type": "clock", "cap": self.settings["clock"]["silence_min"] * 60})
        await self.update_summary()             # clock mode changes every split
        return web.json_response(self.settings)

    async def api_character(self, request: web.Request) -> web.Response:
        """Dashboard picked the character to follow for a player (null = automatic)."""
        body = await request.json()
        player, char = body.get("player"), body.get("character") or None
        ws = self.agent_ws.get(player)
        if ws is None:
            raise web.HTTPConflict(text=f"{player} is offline")
        if not await self.to_agent(ws, {"type": "set_character", "name": char}):
            raise web.HTTPConflict(text=f"{player}'s PC did not answer")
        log.info("%s: follow %s", player, char or "auto")
        return web.json_response({"ok": True})

    # ---------------------------------------------------------------- sound library
    async def library_changed(self) -> web.Response:
        """Push the library to every screen; events using a deleted sound go silent, and a
        player's own choice of it goes back to everyone's sound."""
        await self.broadcast({"type": "library", "library": self.library.listing()})
        cleaned = settings_mod.clean(self.settings, self.library.ids())
        if cleaned != self.settings:
            self.settings = cleaned
            self._dirty = True
            await self.broadcast({"type": "settings", "settings": self.settings})
        for name, own in list(self.player_sounds.items()):
            if sounds_mod.clean_own(own, self.library.ids()) != own:
                await self.set_player_sounds(name, own)
        return web.json_response(self.library.listing())

    async def set_player_sounds(self, name: str, raw: dict) -> dict:
        own = sounds_mod.clean_own(raw, self.library.ids())
        if own:
            self.player_sounds[name] = own
        else:
            self.player_sounds.pop(name, None)
        self._dirty = True
        await self.broadcast({"type": "player_sounds", "player": name, "events": own})
        return own

    async def api_player_sounds(self, request: web.Request) -> web.Response:
        """{events: {key: {sound, vol, tts}}}: one player's own sounds, replacing their
        previous ones. Events left out are the same as everyone's."""
        name = request.match_info["name"]
        if name not in self.players:
            raise web.HTTPNotFound(text=f"No player called {name}.")
        try:
            events = (await request.json())["events"]
        except (ValueError, KeyError, TypeError):
            events = None
        if not isinstance(events, dict):
            raise web.HTTPBadRequest(text="expected {events: {...}}")
        return web.json_response({"events": await self.set_player_sounds(name, events)})

    async def api_sounds_get(self, _request: web.Request) -> web.Response:
        return web.json_response(self.library.listing())

    async def api_sounds_upload(self, request: web.Request) -> web.Response:
        """multipart: file (+ optional name). Answers {id, library} or 400 with a message."""
        try:
            reader = await request.multipart()
            data, filename, name = b"", "sound", None
            async for part in reader:
                if part.name == "file":
                    filename = part.filename or filename
                    while chunk := await part.read_chunk():
                        data += chunk
                        if len(data) > sounds_mod.MAX_FILE:
                            raise ValueError(f"{filename} is bigger than 2 MB: the limit per sound.")
                elif part.name == "name":
                    name = (await part.text()).strip() or None
            sid = self.library.add(data, filename, name)
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e))
        log.info("sound added: %s (%s)", sid, filename)
        await self.library_changed()
        return web.json_response({"id": sid, "library": self.library.listing()})

    async def api_sounds_rescan(self, _request: web.Request) -> web.Response:
        self.library.scan()
        return await self.library_changed()

    async def api_sound_rename(self, request: web.Request) -> web.Response:
        body = await request.json()
        try:
            self.library.rename(request.match_info["sid"], str(body.get("name") or ""))
        except KeyError:
            raise web.HTTPNotFound(text="no such sound")
        return await self.library_changed()

    async def api_sound_delete(self, request: web.Request) -> web.Response:
        try:
            self.library.delete(request.match_info["sid"])
        except KeyError:
            raise web.HTTPNotFound(text="no such sound")
        return await self.library_changed()

    async def sound_file(self, request: web.Request) -> web.FileResponse:
        path = self.library.path(request.match_info["sid"])
        if path is None or not path.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(path)

    # ---------------------------------------------------------------- leveling guides
    async def guides_changed(self, extra: dict | None = None) -> web.Response:
        listing = self.guides.listing()
        await self.broadcast({"type": "guides", "guides": listing})
        return web.json_response({**(extra or {}), "guides": listing})

    async def _guide_call(self, fn, *args):
        try:
            return fn(*args)
        except KeyError:
            raise web.HTTPNotFound(text="That build is gone (deleted from another screen?).")
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e))

    async def _read_upload(self, request: web.Request, limit: int, too_big: str) -> tuple[bytes, dict]:
        """Multipart: the "file" part (checked against `limit` while reading) and the text fields."""
        data, fields = b"", {}
        async for part in await request.multipart():
            if part.name == "file":
                while chunk := await part.read_chunk():
                    data += chunk
                    if len(data) > limit:
                        raise web.HTTPBadRequest(text=too_big)
            elif part.name:
                fields[part.name] = (await part.text()).strip()
        return data, fields

    async def api_guides_get(self, _request: web.Request) -> web.Response:
        return web.json_response(self.guides.listing())

    async def api_guide_create(self, request: web.Request) -> web.Response:
        """{owner, name?, copy_from?}: a new build, empty or a copy of any build."""
        body = await request.json()
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="expected a JSON object")
        b = await self._guide_call(self.guides.create, str(body.get("owner") or ""), str(body.get("name") or ""),
                                   body.get("copy_from") or None, None, str(body.get("game") or self.game.id))
        return await self.guides_changed({"id": b["id"]})

    async def api_guide_active(self, request: web.Request) -> web.Response:
        """{player, build}: the build that player's viewer follows (every screen)."""
        body = await request.json()
        await self._guide_call(self.guides.set_active, str(body.get("player") or ""), str(body.get("build") or ""))
        return await self.guides_changed()

    async def api_guide_picture(self, request: web.Request) -> web.Response:
        """multipart: file, act, caption (optional). Adds the picture at the end of the act."""
        bid = request.match_info["bid"]
        data, f = await self._read_upload(request, guides_mod.MAX_FILE, "That picture is bigger than 5 MB: the limit.")
        name = await self._guide_call(self.guides.add_picture, bid, f.get("act", ""), data, f.get("caption", ""))
        log.info("guide picture added: %s act %s (%s)", bid, f.get("act"), name)
        return await self.guides_changed({"img": name})

    async def api_guide_update(self, request: web.Request) -> web.Response:
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="expected a JSON object")
        await self._guide_call(self.guides.update, request.match_info["bid"], body)
        return await self.guides_changed()

    async def api_guide_delete(self, request: web.Request) -> web.Response:
        await self._guide_call(self.guides.delete, request.match_info["bid"])
        return await self.guides_changed()

    async def api_guide_export(self, request: web.Request) -> web.Response:
        bid = request.match_info["bid"]
        data = await self._guide_call(self.guides.export, bid)
        b = self.guides.get(bid)
        fname = re.sub(r"[^A-Za-z0-9_\- ]+", "", f"{b['owner']} - {b['name']}").strip() or "guide"
        return web.Response(body=data, content_type="application/zip",
                            headers={"Content-Disposition": f'attachment; filename="{fname}.zip"'})

    async def api_guide_import(self, request: web.Request) -> web.Response:
        """multipart: file (.zip from Export), owner. A new build for that player."""
        data, f = await self._read_upload(request, guides_mod.MAX_IMPORT, "That file is bigger than 60 MB.")
        b = await self._guide_call(self.guides.import_zip, f.get("owner", ""), data)
        log.info("guide imported for %s: %s", b["owner"], b["name"])
        return await self.guides_changed({"id": b["id"]})

    async def guide_image(self, request: web.Request) -> web.FileResponse:
        path = self.guides.path(request.match_info["name"])
        if path is None:
            raise web.HTTPNotFound()
        # Names are content hashes: the file behind a name never changes.
        return web.FileResponse(path, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    # ---------------------------------------------------------------- world maps
    def _maps_editable(self) -> None:
        if not self.maps.edit:
            raise web.HTTPForbidden(text="The map editor is off: start the hub with --edit-maps.")

    async def _map_call(self, fn, *args) -> web.Response:
        try:
            fn(*args)
        except KeyError:
            raise web.HTTPNotFound(text="No such act.")
        except ValueError as e:
            raise web.HTTPBadRequest(text=str(e))
        return web.json_response(self.maps.listing())

    async def api_maps_get(self, _request: web.Request) -> web.Response:
        return web.json_response(self.maps.listing())

    async def api_map_update(self, request: web.Request) -> web.Response:
        """{pins?: {zone: [x, y] | "off" | null}, crop?: [x, y, w] | null}: see WorldMaps.update."""
        self._maps_editable()
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise web.HTTPBadRequest(text="expected a JSON object")
        return await self._map_call(self.maps.update, request.match_info["game"], request.match_info["act"], body)

    async def api_map_image(self, request: web.Request) -> web.Response:
        """multipart: file (JPEG). The act's picture."""
        self._maps_editable()
        data, _ = await self._read_upload(request, worldmap_mod.MAX_FILE, "That picture is bigger than 5 MB: the limit.")
        return await self._map_call(self.maps.set_image, request.match_info["game"], request.match_info["act"], data)

    async def api_state(self, _request: web.Request) -> web.Response:
        return web.json_response(self.full_payload())

    async def api_zones(self, _request: web.Request) -> web.Response:
        return web.json_response(self.game.layout)

    async def index(self, _request: web.Request) -> web.FileResponse:
        """The dashboard: one page; the browser picks the view from the address
        (/ desktop or phone, /tv, /player/<name>)."""
        return web.FileResponse(BASE / "static" / "app" / "index.html")

    # ---------------------------------------------------------------- discovery
    def beacon_info(self) -> dict:
        info = {"app": APP_ID, "port": self.port}
        if self.key:   # online mode: PCs on this LAN are trusted, so they join without the link
            info["key"] = self.key
        return info

    async def beacon(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        payload = json.dumps(self.beacon_info()).encode()
        while True:
            try:
                sock.sendto(payload, ("255.255.255.255", BEACON_PORT))
            except OSError as e:
                log.debug("beacon send failed: %s", e)
            await asyncio.sleep(2)


def make_app(hub: Hub) -> web.Application:
    """The web app: every route, behind the room-key check (which lets all through in LAN mode)."""
    @web.middleware
    async def no_stale_files(request, handler):
        # Browsers must re-check the dashboard's files, so an update is picked up on reload.
        resp = await handler(request)
        if not request.path.startswith(("/ws/", "/api/", "/guides/img/")):   # guide pictures never change
            resp.headers["Cache-Control"] = "no-cache"
        return resp

    app = web.Application(middlewares=[access.middleware(lambda: hub.key), no_stale_files],
                          client_max_size=max(sounds_mod.MAX_FILE, guides_mod.MAX_FILE) + 256 * 1024)
    app.add_routes([
        web.get("/", hub.index),
        web.get("/tv", hub.index),
        web.get("/race", hub.index),
        web.get("/endgame", hub.index),
        web.get("/events", hub.index),
        web.get("/player/{name}", hub.index),
        web.get("/guide", hub.index),
        web.get("/guide/{name}", hub.index),
        web.get("/map", hub.index),
        web.get("/map/edit", hub.index),
        web.get("/ws/agent", hub.ws_agent),
        web.get("/ws/view", hub.ws_view),
        web.get("/api/state", hub.api_state),
        web.get("/api/zones", hub.api_zones),
        web.post("/api/race", hub.api_race),
        web.post("/api/character", hub.api_character),
        web.post("/api/players/{name}/sounds", hub.api_player_sounds),
        web.get("/api/settings", hub.api_settings_get),
        web.post("/api/settings", hub.api_settings_post),
        web.get("/api/sounds", hub.api_sounds_get),
        web.post("/api/sounds", hub.api_sounds_upload),
        web.post("/api/sounds/rescan", hub.api_sounds_rescan),
        web.post("/api/sounds/{sid}", hub.api_sound_rename),
        web.delete("/api/sounds/{sid}", hub.api_sound_delete),
        web.get("/sounds/{sid}", hub.sound_file),
        web.get("/api/guides", hub.api_guides_get),
        web.post("/api/guides", hub.api_guide_create),
        web.post("/api/guides/active", hub.api_guide_active),
        web.post("/api/guides/import", hub.api_guide_import),
        web.post("/api/guides/b/{bid}", hub.api_guide_update),
        web.delete("/api/guides/b/{bid}", hub.api_guide_delete),
        web.post("/api/guides/b/{bid}/pictures", hub.api_guide_picture),
        web.get("/api/guides/b/{bid}/export", hub.api_guide_export),
        web.get("/guides/img/{name}", hub.guide_image),
        web.get("/api/maps", hub.api_maps_get),
        web.post("/api/maps/{game}/{act}", hub.api_map_update),
        web.post("/api/maps/{game}/{act}/image", hub.api_map_image),
        web.static("/static", BASE / "static"),
    ])
    return app


def main() -> None:
    ap = argparse.ArgumentParser(description="PoE LAN Tracker hub")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-beacon", action="store_true", help="disable LAN auto-discovery")
    ap.add_argument("--state", default=str(BASE / "hub_state.json"),
                    help="file where the hub keeps players/events between restarts")
    ap.add_argument("--sounds", default=str(BASE / "sounds"),
                    help="folder for uploaded TV sounds (kept when you update the tracker)")
    ap.add_argument("--guides", default=str(BASE / "guides"),
                    help="folder for the leveling guides (copy it to take your guides along)")
    ap.add_argument("--edit-maps", action="store_true",
                    help="allow the world map editor (/map/edit), which changes static/maps/")
    ap.add_argument("--online", action="store_true",
                    help="online mode: players on other networks can join; everything needs the room key")
    ap.add_argument("--public-url", metavar="URL",
                    help="online mode: the address players outside the LAN use (Tailscale, port forward, your own tunnel); "
                         "default: a Cloudflare quick tunnel if cloudflared is installed")
    ap.add_argument("--new-key", action="store_true",
                    help="online mode: make a new room key (the old join link stops working)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    if (args.public_url or args.new_key) and not args.online:
        ap.error("--public-url and --new-key go with --online")

    hub = Hub(args.port, Path(args.state), Path(args.sounds), Path(args.guides),
              edit_maps=args.edit_maps)
    if args.online:
        hub.go_online(args.public_url, args.new_key)
    app = make_app(hub)
    lan = f"http://{lan_ip()}:{args.port}"
    # Online without an address of its own: a Cloudflare quick tunnel, if cloudflared is installed.
    use_tunnel = args.online and not args.public_url and tunnel_mod.find_cloudflared() is not None

    def online_links(fresh: bool = False) -> None:
        if hub.public_url:
            link = access.join_link(hub.public_url, hub.key)
            print(f"\n  {'NEW ' if fresh else ''}Join link for everyone:  {link}")
            print(f'  Players\' agents:   poe-agent.exe --join "{link}"')
            print(f'                     (or: python agent.py --join "{link}")')
            if fresh:
                print("  (the tunnel restarted, so the address changed: send this link again;"
                      " agents offer to paste it)\n")
        print(f"  On this network:   {access.join_link(lan, hub.key)}   (agents here join on their own)")
        print(f"  Room key: {hub.key}   (python hub.py --online --new-key makes a new one)\n", flush=True)

    def tunnel_url(url: str) -> None:
        fresh = hub.public_url is not None and hub.public_url != url
        hub.public_url = url
        online_links(fresh)

    async def on_startup(_app):
        _app["tasks"] = [asyncio.create_task(hub.saver())]
        if not args.no_beacon:
            _app["tasks"].append(asyncio.create_task(hub.beacon()))
        if use_tunnel:
            print("  Opening a Cloudflare tunnel for players outside this network...", flush=True)
            _app["tunnel"] = tunnel_mod.Tunnel(args.port, tunnel_url)
            _app["tasks"].append(asyncio.create_task(_app["tunnel"].keep_running()))

    async def on_cleanup(_app):
        for t in _app["tasks"]:
            t.cancel()
        if "tunnel" in _app:
            await _app["tunnel"].stop()

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    if hub.key:
        print("\n  PoE LAN Tracker hub — ONLINE mode (everything needs the room key)")
        if not hub.public_url and not use_tunnel:
            print("  No public address: only this network can join for now. For players elsewhere,"
                  f"\n  install cloudflared ({tunnel_mod.INSTALL_HINT}) and restart,"
                  "\n  or give an address with --public-url (Tailscale, port forwarding).")
        if use_tunnel:
            print(f"  On this network:   {access.join_link(lan, hub.key)}   (the link for everyone follows)")
        else:
            online_links()
    else:
        print(f"\n  PoE LAN Tracker hub — dashboard: {lan}   (TV: {lan}/tv)")
        others = sorted(set(all_ips()) - {lan_ip()})
        if others:
            print("  This PC also has: " + ", ".join(f"http://{ip}:{args.port}" for ip in others)
                  + "\n  (if the first address doesn't work from another PC, try these)")
    print(f"  State file: {args.state}")
    print(f"  Sounds folder: {args.sounds}")
    print(f"  Guides folder: {args.guides}   (leveling guide: {lan}/guide)")
    if args.edit_maps:
        print(f"  Map editor: {lan}/map/edit   (changes static/maps/)")
    print(flush=True)
    web.run_app(app, port=args.port, print=None)


if __name__ == "__main__":
    main()
