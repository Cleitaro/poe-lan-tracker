"""PoE LAN Tracker agent — run on each player's PC.

    python agent.py --player Kolby
    python agent.py --player Kolby --character KolbyWitch --log "D:/Games/Path of Exile/logs/Client.txt"

Only reads Client.txt (the log file Path of Exile writes to disk) and sends small
JSON messages to the hub on the LAN. It never touches the game process.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import socket
import sys
import time
from pathlib import Path

import aiohttp

import games
from logparse import Tracker

BEACON_PORT = 8766
APP_ID = "poe-lan-tracker"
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
    for key in ("player", "character", "log", "hub"):
        val = getattr(args, key)
        if val:
            cfg[key] = val
    if args.game and args.game != "auto":
        cfg["game"] = args.game
        # A Client.txt saved for the other game (e.g. from a PoE 1 night): look for this one's.
        if cfg.get("log") and not args.log and games.detect(cfg["log"]) != args.game and "Path of Exile" in cfg["log"]:
            cfg["log"] = find_log(args.game) or cfg["log"]
    elif args.game == "auto":
        cfg.pop("game", None)
    if not cfg.get("player"):
        cfg["player"] = input("Your name for the dashboard: ").strip() or socket.gethostname()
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
    return cfg


class Agent:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.game = cfg.get("game") or game_of(cfg["log"])
        log.info("game: %s", games.get(self.game).name)
        self.tracker = Tracker(cfg.get("character"), self.game)
        self.queue: asyncio.Queue = asyncio.Queue()
        self.changed = asyncio.Event()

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
                            self.queue.put_nowait(ev)
                        self.changed.set()
            except OSError as e:
                log.warning("read error: %s", e)
            await asyncio.sleep(POLL_INTERVAL)

    # ---------------------------------------------------------------- hub link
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
            while True:
                got = await loop.run_in_executor(None, recv)
                if not got:
                    continue
                data, (ip, _) = got
                try:
                    msg = json.loads(data)
                except ValueError:
                    continue
                if msg.get("app") == APP_ID:
                    return f"{ip}:{msg['port']}"
        finally:
            sock.close()

    async def link(self) -> None:
        async with aiohttp.ClientSession() as session:
            while True:
                hub = await self.discover()
                url = f"ws://{hub}/ws/agent"
                try:
                    async with session.ws_connect(url, heartbeat=10) as ws:
                        log.info("connected to hub %s", hub)
                        await ws.send_json({"type": "hello", "player": self.cfg["player"],
                                            "sent_at": time.time()})
                        tasks = [asyncio.create_task(self._pump(ws)),
                                 asyncio.create_task(self._recv(ws))]
                        _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                        for t in pending:
                            t.cancel()
                except (aiohttp.ClientError, OSError) as e:
                    log.warning("hub %s unreachable: %s", hub, e)
                log.info("reconnecting in 3s")
                await asyncio.sleep(3)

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
                if not self.cfg.get("_no_save"):
                    save = {k: v for k, v in self.cfg.items() if not k.startswith("_")}
                    if "_saved_hub" in self.cfg:   # solo mode: keep the LAN hub address on disk
                        save["hub"] = self.cfg["_saved_hub"]
                        if not save["hub"]:
                            del save["hub"]
                    CONFIG.write_text(json.dumps(save, indent=2), encoding="utf-8")
            else:
                continue
            for ev in evs:
                self.queue.put_nowait(ev)
            self.changed.set()

    async def _pump(self, ws) -> None:
        self.changed.set()
        while not ws.closed:
            try:
                await asyncio.wait_for(self.changed.wait(), timeout=HEARTBEAT)
            except asyncio.TimeoutError:
                pass
            self.changed.clear()
            while not self.queue.empty():
                ev = self.queue.get_nowait()
                await ws.send_json({"type": "event", "event": ev, "sent_at": time.time()})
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
    ap.add_argument("--hub", help="hub address host:port (default: auto-discover)")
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
