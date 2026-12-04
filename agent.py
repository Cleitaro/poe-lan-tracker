"""PoE LAN Tracker agent — run on each player's PC.

    python agent.py --player Kolby
    python agent.py --player Kolby --character KolbyWitch --log "D:/Games/Path of Exile/logs/Client.txt"

    python agent.py --join "https://….trycloudflare.com/?key=…"   (online: the host's join link)

Only reads Client.txt (the log file Path of Exile writes to disk) and sends small
JSON messages to the hub (on the LAN, or online with the join link). It never touches
the game process.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path

import aiohttp

import access
import games
from logparse import Tracker

BEACON_PORT = 8766
APP_ID = "poe-lan-tracker"
OFFER_AFTER = 30              # s without the hub: offer to paste a new join link
POLL_INTERVAL = 0.25          # seconds between log checks (just a file size check)
HEARTBEAT = 5                 # resend state at least this often
REPLAY_BYTES = 8 * 1024 * 1024
REPLAY_HOURS = 12             # ignore older log lines when rebuilding state at start
STRAND_SCAN = 200 * 1024 * 1024   # look this far back for the character's start (its first zone)

CONFIG = Path(sys.argv[0]).resolve().parent / "agent_config.json"

log = logging.getLogger("agent")


def find_log(game: str | None = None) -> str | None:
    """The usual Client.txt of that game; without a game, the most recently written one."""
    found = [p for g in ([games.get(game)] if game else games.GAMES.values())
             for p in g.log_paths if os.path.isfile(p)]
    return max(found, key=os.path.getmtime) if found else None


def game_of(path: str) -> str:
    """Which game writes this log: its folder, else the area ids in its last megabyte."""
    sample = b""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - 1024 * 1024))
            sample = f.read()
    except OSError:
        pass
    return games.detect(path, sample)


def load_config(args) -> dict:
    cfg = {}
    if CONFIG.exists():
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    # First run by hand (no saved name, none given): also ask for a join link.
    first_run = not cfg.get("player") and not args.player and sys.stdin is not None and sys.stdin.isatty()
    for key in ("player", "character", "log", "hub"):
        val = getattr(args, key)
        if val:
            cfg[key] = val
    if args.join:
        cfg["hub"] = args.join
    if args.game and args.game != "auto":
        cfg["game"] = args.game
        # A Client.txt saved for the other game (e.g. from a PoE 1 night): look for this one's.
        if cfg.get("log") and not args.log and games.detect(cfg["log"]) != args.game and "Path of Exile" in cfg["log"]:
            cfg["log"] = find_log(args.game) or cfg["log"]
    elif args.game == "auto":
        cfg.pop("game", None)
    if not cfg.get("player"):
        cfg["player"] = input("Your name for the dashboard: ").strip() or socket.gethostname()
    if first_run and not cfg.get("hub") and not args.solo:
        link = input("Join link from the host (online), or press Enter to find the hub on this network: ")
        if access.looks_like_hub(link):
            cfg["hub"] = link.strip().strip('"')
    if not cfg.get("log"):
        cfg["log"] = find_log(cfg.get("game"))
        if not cfg["log"]:
            cfg["log"] = input("Path to Path of Exile (or Path of Exile 2) logs\\Client.txt: ").strip().strip('"')
    if not args.no_save:
        CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    cfg["_no_save"] = args.no_save
    if args.solo:   # this PC's own hub, for this run only (the saved hub address is kept for the LAN)
        cfg["_saved_hub"] = cfg.get("hub")
        cfg["hub"] = f"127.0.0.1:{args.solo_port}"
        cfg["_solo"] = True
    return cfg


class Agent:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.game = cfg.get("game") or game_of(cfg["log"])
        log.info("game: %s", games.get(self.game).name)
        self.tracker = Tracker(cfg.get("character"), self.game)
        self.pending: collections.deque = collections.deque()   # events not yet delivered to the hub
        self.changed = asyncio.Event()
        self.beacon_key: str | None = None     # online hub on this LAN: the key from its beacon
        self.relink = asyncio.Event()          # a new join link was pasted: reconnect now
        self.ws = None
        self.down_since = time.time()
        self.offered = False

    # ---------------------------------------------------------------- log tailing
    def find_strand(self, path: str, size: int) -> int | None:
        """Offset of the last line where a character entered the first zone (the Twilight
        Strand, the Riverbank), so the personal clock is rebuilt from the character's start
        even days later."""
        mark = f'area "{games.get(self.game).start_zone}"'.encode()
        chunk = 4 * 1024 * 1024
        end = size
        with open(path, "rb") as f:
            while end > 0 and size - end < STRAND_SCAN:
                start = max(0, end - chunk)
                f.seek(start)
                data = f.read(end - start + len(mark))   # overlap so a match isn't split
                i = data.rfind(mark)
                if i >= 0:
                    return start + data.rfind(b"\n", 0, i) + 1
                end = start
        return None

    def replay(self, path: str) -> int:
        """Rebuild state from the existing log; return the offset to tail from.

        Normally from the current character's start (its last Twilight Strand entry, up to
        200 MB back), else the last 8 MB / 12 h."""
        size = os.path.getsize(path)
        strand = self.find_strand(path, size)
        from_strand = strand is not None
        cutoff = 0 if from_strand else time.time() - REPLAY_HOURS * 3600
        begin = strand if from_strand else max(0, size - REPLAY_BYTES)
        with open(path, "rb") as f:
            f.seek(begin)
            data = f.read(size - begin)
        lines = data.decode("utf-8", errors="replace").splitlines()
        if not from_strand and begin > 0:
            lines = lines[1:]  # first line is probably partial
        n = 0
        for line in lines:
            evs = self.tracker.feed(line)
            if self.tracker.state["last_log_at"] and self.tracker.state["last_log_at"] < cutoff:
                # Too old: forget it, keep only the character lock.
                self.tracker.__init__(self.cfg.get("character"), self.game)
                continue
            n += 1 if evs else 0
        log.info("replayed %d lines (%s)", len(lines),
                 "from the character's start" if from_strand else f"last {REPLAY_BYTES // 2**20} MB")
        return size

    async def tail(self) -> None:
        path = self.cfg["log"]
        while not os.path.isfile(path):
            log.warning("log file not found yet: %s (retrying)", path)
            await asyncio.sleep(5)
        pos = self.replay(path)
        self.changed.set()
        buf = b""
        while True:
            try:
                size = os.path.getsize(path)
                if size < pos:          # log was truncated / recreated
                    pos, buf = 0, b""
                if size > pos:
                    with open(path, "rb") as f:
                        f.seek(pos)
                        chunk = f.read(size - pos)
                    pos += len(chunk)
                    buf += chunk
                    *lines, buf = buf.split(b"\n")
                    for raw in lines:
                        for ev in self.tracker.feed(raw.decode("utf-8", errors="replace")):
                            self.pending.append(ev)
                        self.changed.set()
            except OSError as e:
                log.warning("read error: %s", e)
            await asyncio.sleep(POLL_INTERVAL)

    # ---------------------------------------------------------------- hub link
    def save_config(self) -> None:
        if self.cfg.get("_no_save"):
            return
        save = {k: v for k, v in self.cfg.items() if not k.startswith("_")}
        if "_saved_hub" in self.cfg:   # solo mode: keep the LAN hub address on disk
            save["hub"] = self.cfg["_saved_hub"]
            if not save["hub"]:
                del save["hub"]
        CONFIG.write_text(json.dumps(save, indent=2), encoding="utf-8")

    async def discover(self) -> str:
        if self.cfg.get("hub"):
            return self.cfg["hub"]
        log.info("looking for the hub on the LAN (UDP %d)...", BEACON_PORT)
        loop = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("", BEACON_PORT))
        sock.settimeout(1.0)

        def recv():
            try:
                return sock.recvfrom(1024)
            except socket.timeout:
                return None

        try:
            while not self.cfg.get("hub"):   # a pasted join link ends the search
                got = await loop.run_in_executor(None, recv)
                if not got:
                    continue
                data, (ip, _) = got
                try:
                    msg = json.loads(data)
                except ValueError:
                    continue
                if msg.get("app") == APP_ID:
                    self.beacon_key = msg.get("key")   # an online hub: this LAN is trusted
                    return f"{ip}:{msg['port']}"
        finally:
            sock.close()
        return self.cfg["hub"]

    # A host who restarts an online hub may get a new address: let the player paste it.
    def offer_new_link(self) -> None:
        if self.offered or self.cfg.get("_solo") or not sys.stdin or not sys.stdin.isatty():
            return
        self.offered = True
        print("\n  Can't reach the hub. If the host restarted it with a new link, paste the new"
              "\n  join link here and press Enter (or just wait: the agent keeps trying).\n", flush=True)
        loop = asyncio.get_running_loop()

        def read():
            for line in sys.stdin:
                if access.looks_like_hub(line):
                    loop.call_soon_threadsafe(self.use_link, line.strip().strip('"'))
                elif line.strip():
                    print("  That doesn't look like a join link (https://…/?key=…).", flush=True)

        threading.Thread(target=read, daemon=True).start()

    def use_link(self, link: str) -> None:
        log.info("new hub link: %s", access.parse_hub(link)[0].rsplit("/ws/", 1)[0])
        self.cfg["hub"] = link
        if "_saved_hub" in self.cfg:
            self.cfg["_saved_hub"] = link
        self.save_config()
        self.relink.set()
        if self.ws is not None:
            asyncio.ensure_future(self.ws.close())

    async def watch_link(self) -> None:
        while True:
            await asyncio.sleep(5)
            if self.ws is None and time.time() - self.down_since > OFFER_AFTER:
                self.offer_new_link()

    async def link(self) -> None:
        asyncio.ensure_future(self.watch_link())
        async with aiohttp.ClientSession() as session:
            while True:
                self.relink.clear()
                url, key = access.parse_hub(await self.discover())
                key = key or self.beacon_key
                where = url.rsplit("/ws/", 1)[0]
                try:
                    async with session.ws_connect(url, heartbeat=10,
                                                  headers={access.HEADER: key} if key else None) as ws:
                        self.ws = ws
                        log.info("connected to hub %s", where)
                        await ws.send_json({"type": "hello", "player": self.cfg["player"],
                                            "sent_at": time.time()})
                        tasks = [asyncio.create_task(self._pump(ws)),
                                 asyncio.create_task(self._recv(ws))]
                        _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                        for t in pending:
                            t.cancel()
                except aiohttp.WSServerHandshakeError as e:
                    if e.status == 401:
                        log.warning("the hub %s refused the room key: ask the host for the join link", where)
                    else:
                        log.warning("hub %s answered %s", where, e.status)
                except (aiohttp.ClientError, OSError, asyncio.TimeoutError) as e:
                    log.warning("hub %s unreachable: %s", where, e or type(e).__name__)
                finally:
                    if self.ws is not None:
                        self.ws = None
                        self.down_since = time.time()
                if not self.cfg.get("hub"):
                    self.beacon_key = None      # LAN discovery again: the hub may have moved
                log.info("reconnecting in 3s")
                try:
                    await asyncio.wait_for(self.relink.wait(), 3)
                except asyncio.TimeoutError:
                    pass

    async def _recv(self, ws) -> None:
        """Commands from the hub: character exclusions and manual choice."""
        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                continue
            data = json.loads(msg.data)
            if data.get("type") == "clock":
                self.tracker.set_cap(data.get("cap", 1200))
                self.changed.set()
                continue
            if data.get("type") == "exclude":
                evs = self.tracker.set_excluded(data.get("names") or [])
            elif data.get("type") == "set_character":
                name = data.get("name") or None
                evs = self.tracker.set_manual(name)
                log.info("dashboard: follow %s", name or "auto")
                if name:
                    self.cfg["character"] = name
                else:
                    self.cfg.pop("character", None)
                self.save_config()
            else:
                continue
            self.pending.extend(evs)
            self.changed.set()

    async def _pump(self, ws) -> None:
        self.changed.set()
        while not ws.closed:
            try:
                await asyncio.wait_for(self.changed.wait(), timeout=HEARTBEAT)
            except asyncio.TimeoutError:
                pass
            self.changed.clear()
            while self.pending:
                ev = self.pending[0]   # removed only once sent: a dropped connection loses nothing
                await ws.send_json({"type": "event", "event": ev, "sent_at": time.time()})
                self.pending.popleft()
                log.info("%s", ev["text"])
            await ws.send_json({"type": "state", "state": self.tracker.state,
                                "sent_at": time.time()})

    async def run(self) -> None:
        await asyncio.gather(self.tail(), self.link())


def main() -> None:
    ap = argparse.ArgumentParser(description="PoE LAN Tracker agent")
    ap.add_argument("--player", help="your name on the dashboard")
    ap.add_argument("--character", help="character name to follow (default: auto-detect)")
    ap.add_argument("--log", help="path to Path of Exile (or Path of Exile 2) logs/Client.txt")
    ap.add_argument("--game", choices=["auto", "poe1", "poe2"],
                    help="which game this PC plays (default: from the log's folder and contents); saved")
    ap.add_argument("--hub", help="hub address host:port or join link (default: auto-discover on the LAN)")
    ap.add_argument("--join", metavar="LINK",
                    help="online: the join link the host shared (https://…/?key=…); saved")
    ap.add_argument("--no-save", action="store_true", help="don't write agent_config.json")
    ap.add_argument("--solo", action="store_true",
                    help="use the hub on this PC (solo mode, see start_solo.bat); not saved")
    ap.add_argument("--solo-port", type=int, default=8765, help=argparse.SUPPRESS)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    cfg = load_config(args)
    log.info("player=%s character=%s log=%s", cfg["player"], cfg.get("character") or "auto",
             cfg["log"])
    if not os.path.isfile(cfg["log"]):
        log.warning("no file at %s yet: waiting for the game to create it", cfg["log"])
    try:
        asyncio.run(Agent(cfg).run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
