"""Parse Path of Exile 1 and 2 Client.txt lines into a player state + events.

The game (games.py) gives the zones, the number of acts and the endgame rules; the log
lines themselves are the same in both games.

Only reads the log file the game writes to disk. No memory reading,
no packet inspection, no input sent to the game.
"""
from __future__ import annotations

import re
import time
from collections import Counter, deque
from datetime import datetime

import games

# 2026/11/06 21:00:03 123456789 cffb0734 [DEBUG Client 1234] Generating level 2 area "1_1_2" with seed 12345
LINE_RE = re.compile(
    r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \d+ \S+ \[(\w+) Client \d+\] (.*)$"
)
GEN_RE = re.compile(r'^Generating level (\d+) area "([^"]+)" with seed (\d+)')
# Lines the game translates: English and French clients. The French wording is the game's own text;
# "area entered" can start with display tags: ": <<set:M>><<set:S>>Vous êtes à présent dans : ...".
ENTER_RE = re.compile(r"^: (?:<<[^<>]*>>)*(?:You have entered|Vous êtes à présent dans\s?:) (.+?)\.?$")
# ": Kolby (Witch) is now level 12". Generic fallback for the other languages:
# a system line with "Name (Class) ... <number>" at the end.
LEVEL_RE = re.compile(r"^: (\S+) \(([^)]+)\) (?:is now level|a atteint le niveau) (\d+)\.?$")
LEVEL_FALLBACK_RE = re.compile(r"^: (\S+) \(([^)]+)\) \D*?(\d+)\s*\.?$")
SLAIN_RE = re.compile(r"^: (\S+) (?:has been slain|vient de mourir)\.$")
INSTANCE_RE = re.compile(r"Connecting to instance server at (\S+)")
# Written when the game starts: the time before it (since the previous line) the game was closed.
SESSION_RE = re.compile(r"^(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) \*+ LOG FILE OPENING")
AFK_RE = re.compile(r"^: (?:AFK mode is now|Le mode Absent \(AFK\) est) (ON|OFF|désormais activé|désactivé)")
SPEAKER_RE = re.compile(r"^([^:#@$%&<>]{3,48}): \S")


RUN_KINDS = ("map", "boss")         # instances tracked as individual runs
KEEP_RUNS = 15
KEEP_BOSSES = 10
STINT_CAP = {"town": 600, "hideout": 600}   # cap AFK time counted in safe zones (s)
STINT_CAP_DEFAULT = 3600
WINDOW = 20          # character detection: look at the last N level-up lines
FIT, MISFIT = 10, 15  # zone-fit switch: new name within FIT levels of the area, followed one beyond MISFIT
KEEP_SEEN = 8
DEFAULT_CAP = 20 * 60  # personal clock: a silence longer than this stops counting (s)


def parse_ts(s: str) -> float:
    try:
        return datetime.strptime(s, "%Y/%m/%d %H:%M:%S").timestamp()
    except ValueError:
        return time.time()


def map_tier(area_level: int, game: str = "poe1") -> int | None:
    """Map tier from area level: PoE 1 T1 = 68 ... T17 = 84; PoE 2 waystones T1 = 65 ... T16 = 80."""
    return games.get(game).map_tier(area_level)


def bucket_of(kind: str) -> str:
    if kind in ("town", "hideout"):
        return "hideout"
    if kind in ("map", "boss", "league", "campaign"):
        return kind
    if kind == "lab":
        return "league"
    return "other"


class Tracker:
    """Keeps one player's state from a stream of log lines."""

    def __init__(self, character: str | None = None, game: str = "poe1"):
        self.game = games.get(game)
        self.manual: str | None = character or None   # set by config or from the dashboard
        self.excluded: set[str] = set()                 # names owned by other PCs (from the hub)
        self.window: deque[str] = deque(maxlen=WINDOW)  # names of the last level-up lines
        self.chars: dict[str, dict] = {}                # every character name seen in this log
        self.following: str | None = self.manual
        self.state: dict = {
            "game": self.game.id,
            "character": self.following,
            "follow_mode": "manual" if self.manual else "auto",
            "seen": [],            # candidates for the dashboard picker
            "class": None,
            "level": 1,
            "zone": None,          # dict from game.lookup + area_level/seed/entered_at
            "last_waypoint": None,  # name of the last visited zone that has a waypoint
            "instance_server": None,
            "deaths": 0,
            "act_reached": {},     # "1".."<acts>", "<end>" (endgame) -> epoch seconds
            "act_active": {},      # same keys -> personal active seconds when reached
            "level_reached": {},   # "2".."100" -> epoch seconds
            "level_active": {},    # "2".."100" -> personal active seconds when reached
            # Personal clock: starts when a new character enters the first zone
            # (PoE 1: the Twilight Strand; PoE 2: the Riverbank).
            # active = time played, not counting game closed, AFK, or silences beyond `cap`.
            "clock": self._empty_clock(),
            "endgame": self._empty_endgame(),
            "last_log_at": None,
        }

    @staticmethod
    def _empty_clock(cap: int = DEFAULT_CAP) -> dict:
        return {"start": None, "active": 0.0, "last_ts": None, "afk": False, "cap": cap}

    def set_cap(self, seconds: int) -> None:
        """Silence after which the personal clock stops counting (from the hub's settings)."""
        self.state["clock"]["cap"] = max(60, int(seconds))

    def _tick(self, ts: float, counted: bool = True) -> None:
        """Advance the personal clock to `ts`."""
        c = self.state["clock"]
        if c["last_ts"] is not None and ts <= c["last_ts"]:
            return                                    # out of order (PC clock moved back): ignore
        if c["start"] is not None and c["last_ts"] is not None and counted and not c["afk"]:
            c["active"] += min(ts - c["last_ts"], c["cap"])
        c["last_ts"] = ts

    def _start_clock(self, ts: float) -> None:
        cap = self.state["clock"]["cap"]
        self.state["clock"] = {**self._empty_clock(cap), "start": ts, "last_ts": ts}
        self.state["act_active"] = {"1": 0} if "1" in self.state["act_reached"] else {}

    @staticmethod
    def _empty_endgame() -> dict:
        return {
            "runs_total": 0,       # finished map runs
            "map_time": 0.0,       # seconds spent inside finished map runs
            "map_deaths": 0,
            "highest_tier": None,
            "first_map_at": None,
            "boss_attempts": 0,
            "runs": [],            # last finished map runs (newest last)
            "bosses": [],          # last boss runs (newest last)
            "current": None,       # current / last opened map or boss run
            "time_by": {},         # bucket -> seconds (campaign, map, boss, league, hideout)
            "league_time": {},     # league label -> seconds (Delve, Heist, ...)
        }

    # ------------------------------------------------------------------ helpers
    # ------------------------------------------------------------------ character choice
    def _char(self, name: str, ts: float) -> dict:
        return self.chars.setdefault(name, {"class": None, "level": 1, "deaths": 0, "total": 0,
                                            "level_reached": {}, "level_active": {}, "last_ts": ts})

    def _sync(self) -> None:
        """Copy the followed character's record into the public state."""
        st = self.state
        rec = self.chars.get(self.following) if self.following else None
        recent = Counter(self.window)
        st["character"] = self.following
        st["follow_mode"] = "manual" if self.manual else "auto"
        st["class"] = rec["class"] if rec else None
        st["level"] = rec["level"] if rec else 1
        st["deaths"] = rec["deaths"] if rec else 0
        st["level_reached"] = rec["level_reached"] if rec else {}
        st["level_active"] = rec.get("level_active", {}) if rec else {}
        seen = sorted(self.chars.items(), key=lambda kv: kv[1]["last_ts"], reverse=True)[:KEEP_SEEN]
        st["seen"] = [{"name": n, "class": r["class"], "level": r["level"], "total": r["total"],
                       "recent": recent.get(n, 0), "last_ts": r["last_ts"],
                       "excluded": n in self.excluded} for n, r in seen]

    def _pick(self, ts: float) -> list[dict]:
        """Choose the character to follow.

        Manual choice wins. Otherwise: the name with the most level-ups among the last
        WINDOW level-up lines (your own character levels in your log every time; a teammate's
        line would only show up while grouped), skipping names the hub says belong to
        another PC. Ties keep the current choice, so the choice doesn't flap.
        """
        old = self.following
        if self.manual:
            new = self.manual
        else:
            counts = Counter(n for n in self.window if n not in self.excluded)
            if not counts:
                new = old if old and old not in self.excluded else None
            else:
                best = max(counts.values())
                if old in counts and counts[old] == best:
                    new = old
                else:
                    new = next(n for n in reversed(self.window) if counts.get(n) == best)
        self.following = new
        self._sync()
        if new and new != old:
            how = "set from the dashboard" if self.manual else "auto"
            return [{"kind": "follow", "ts": ts, "text": f"now following {new} ({how})"}]
        return []

    def set_manual(self, name: str | None) -> list[dict]:
        """Force a character (None = back to automatic)."""
        self.manual = name or None
        return self._pick(time.time())

    def set_excluded(self, names) -> list[dict]:
        self.excluded = set(names)
        return self._pick(time.time())

    def _new_run(self, ts: float) -> list[dict]:
        """Back in the first zone after progressing: treat as a new character."""
        st = self.state
        if not self.manual:
            self.window.clear()
            self.following = None
        st.update({"act_reached": {}, "act_active": {}, "last_waypoint": None,
                   "endgame": self._empty_endgame(), "clock": self._empty_clock(st["clock"]["cap"])})
        self._sync()
        return [{"kind": "reset", "ts": ts, "text": "started a new character"}]

    def _in_run(self) -> bool:
        """Is the player currently inside the open run (or one of its side areas)?"""
        cur = self.state["endgame"]["current"]
        return bool(cur and cur.get("stint_start"))

    def _close_stint(self, ts: float) -> None:
        """Account the time spent in the zone we are leaving."""
        st, eg = self.state, self.state["endgame"]
        z = st["zone"]
        if not z:
            return
        kind = z.get("kind", "other")
        dur = max(0.0, ts - z["entered_at"])
        dur = min(dur, STINT_CAP.get(kind, STINT_CAP_DEFAULT))
        cur = eg["current"]
        if cur and cur.get("stint_start"):
            cur["time_in"] += dur
            cur["stint_start"] = None
            b = cur["kind"]
        else:
            b = bucket_of(kind)
        eg["time_by"][b] = eg["time_by"].get(b, 0.0) + dur
        if kind == "league" and z.get("label"):
            eg["league_time"][z["label"]] = eg["league_time"].get(z["label"], 0.0) + dur

    def _finish_run(self) -> None:
        eg = self.state["endgame"]
        cur = eg["current"]
        if not cur:
            return
        cur.pop("stint_start", None)
        if cur["kind"] == "map":
            eg["runs_total"] += 1
            eg["map_time"] += cur["time_in"]
            eg["map_deaths"] += cur["deaths"]
            eg["runs"].append(cur)
            del eg["runs"][:-KEEP_RUNS]
        eg["current"] = None

    # ------------------------------------------------------------------ main
    def feed(self, raw: str) -> list[dict]:
        """Process one line; return a list of events ({kind, text, ts, ...})."""
        line = raw.rstrip("\r\n")
        m = LINE_RE.match(line)
        if not m:
            if g := SESSION_RE.match(line):          # game (re)started: it was closed until now
                self._tick(parse_ts(g.group(1)), counted=False)
                self.state["clock"]["afk"] = False
            return []
        ts = parse_ts(m.group(1))
        msg = m.group(3)
        st = self.state
        st["last_log_at"] = ts
        self._tick(ts)

        if g := AFK_RE.match(msg):
            st["clock"]["afk"] = g.group(1) in ("ON", "désormais activé")
            return []

        if g := INSTANCE_RE.search(msg):
            st["instance_server"] = g.group(1)
            return []
        if g := GEN_RE.match(msg):
            return self._on_generate(ts, int(g.group(1)), g.group(2), int(g.group(3)))
        if g := ENTER_RE.match(msg):
            # Readable name for areas we don't know (new maps, hideouts...).
            if st["zone"] and st["zone"]["kind"] in ("other", "hideout") \
                    and st["zone"]["name"] == st["zone"]["id"]:
                st["zone"]["name"] = g.group(1)
            return []

        g = LEVEL_RE.match(msg) or LEVEL_FALLBACK_RE.match(msg)
        if g:
            return self._on_level(ts, g.group(1), g.group(2), int(g.group(3)))

        if g := SLAIN_RE.match(msg):
            name = g.group(1)
            rec = self._char(name, ts)
            rec["deaths"] += 1
            if name != self.following:
                self._sync()
                return []
            st["deaths"] = rec["deaths"]
            z = st["zone"] or {}
            where = z.get("name", "?")
            ev = {"kind": "death", "ts": ts, "zone": where, "run": None, "tier": None,
                  "boss": None, "act": z.get("act")}
            if self._in_run():
                cur = st["endgame"]["current"]
                cur["deaths"] += 1
                ev.update(run=cur["kind"], tier=cur.get("tier"), run_deaths=cur["deaths"])
                if cur["kind"] == "boss":
                    ev["boss"] = cur["label"]
                    ev["text"] = f"died fighting {cur['label']}"
                elif cur.get("tier"):
                    ev["text"] = f"died in a T{cur['tier']} map, {cur['name']}"
            if "text" not in ev:
                act = z.get("act")
                ev["text"] = f"died in {where}" + (f" ({self.game.label(act)})" if act and 1 <= act <= self.game.acts else "")
            return [ev]

        if (g := SPEAKER_RE.match(msg)) and g.group(1) in self.game.mechanics and self._in_run():
            mech = st["endgame"]["current"]["mechanics"]
            label = self.game.mechanics[g.group(1)]
            if label not in mech:
                mech.append(label)
        return []

    def _on_level(self, ts: float, name: str, cls: str, lvl: int) -> list[dict]:
        rec = self._char(name, ts)
        changed = rec["level"] != lvl or rec["class"] != cls
        rec.update({"class": cls, "level": lvl, "last_ts": ts})
        rec["total"] += 1
        rec["level_reached"].setdefault(str(lvl), ts)
        if self.state["clock"]["start"] is not None:
            rec.setdefault("level_active", {}).setdefault(str(lvl), round(self.state["clock"]["active"]))
        self.window.append(name)

        # Logged in on another character? If this name fits the area level and the
        # followed one clearly doesn't, switch right away.
        z, cur = self.state["zone"], self.chars.get(self.following or "")
        if (not self.manual and cur and name != self.following and name not in self.excluded
                and z and z.get("kind") not in ("town", "hideout") and z.get("area_level")
                and abs(lvl - z["area_level"]) <= FIT
                and abs(cur["level"] - z["area_level"]) > MISFIT):
            self.window.clear()
            self.window.append(name)

        events = self._pick(ts)
        if name == self.following and changed:
            events.append({"kind": "level", "ts": ts, "level": lvl, "text": f"is now level {lvl}"})
        return events

    def _on_generate(self, ts: float, area_level: int, area_id: str, seed: int) -> list[dict]:
        st, eg = self.state, self.state["endgame"]
        events: list[dict] = []
        game = self.game
        z = game.lookup(area_id)
        if area_id == game.start_zone and any(int(a) > 1 for a in st["act_reached"]):
            events.extend(self._new_run(ts))
        if area_id == game.start_zone and (not st["act_reached"] or st["clock"]["start"] is None):
            self._start_clock(ts)                     # a new character's first steps

        self._close_stint(ts)
        prev = st["zone"]

        # Side areas inherit the act of where they were opened from.
        if z["kind"] == "subarea" and prev:
            z["act"] = prev.get("act", z["act"])
        zone = {**z, "area_level": area_level, "seed": seed, "entered_at": ts}
        if z["kind"] == "map":
            zone["tier"] = game.map_tier(area_level)
        st["zone"] = zone
        if z["waypoint"] and z["kind"] in ("campaign", "town"):
            st["last_waypoint"] = z["name"]

        # ---- act progression
        # Acts can only go forward; the endgame counts once the last main act was reached
        # (PoE 2: only a map or a boss arena, since a hideout can be claimed in Act 4).
        act, end = z["act"], game.end
        if 1 <= act <= end and str(act) not in st["act_reached"] and z["kind"] != "subarea":
            done = [int(a) for a in st["act_reached"]]
            forward = ((act < end and (not done or act > max(done)))
                       or (act == end and done and max(done) >= game.end_after and game.counts_as_end(z["kind"])))
            if forward:
                st["act_reached"][str(act)] = ts
                c = st["clock"]
                # Entering Act N = Act N-1 finished (Act 1 = the character's start).
                text = ("started the campaign" if act == 1 else "finished the campaign" if act == end
                        else f"finished {game.label(max(done))}" if done else f"finished {game.label(act - 1)}")
                ev = {"kind": "act", "act": act, "ts": ts, "text": text,
                      "done": max(done) if done else None}    # the act just finished
                if c["start"] is not None:
                    st["act_active"][str(act)] = round(c["active"])
                    ev.update(t_active=round(c["active"]), t_wall=round(ts - c["start"]))
                events.append(ev)

        # ---- endgame runs
        cur = eg["current"]
        if z["kind"] in RUN_KINDS:
            if cur and cur["id"] == area_id and cur["seed"] == seed:
                cur["visits"] += 1                      # back through a portal
                cur["stint_start"] = ts
            else:
                self._finish_run()
                run = {
                    "id": area_id, "name": z["name"], "kind": z["kind"],
                    "label": z.get("label"), "unique": z.get("unique", False),
                    "tier": zone.get("tier"), "area_level": area_level, "seed": seed,
                    "started": ts, "time_in": 0.0, "visits": 1, "deaths": 0,
                    "mechanics": [], "stint_start": ts,
                }
                eg["current"] = run
                if z["kind"] == "map":
                    eg["first_map_at"] = eg["first_map_at"] or ts
                    if run["tier"] and (eg["highest_tier"] or 0) < run["tier"]:
                        eg["highest_tier"] = run["tier"]
                    t = f"T{run['tier']} " if run["tier"] else ""
                    events.append({"kind": "map", "ts": ts, "zone": z["name"], "tier": run["tier"],
                                   "text": f"started {t}{z['name']}"})
                else:
                    label = z.get("label") or z["name"]
                    if game.uber_level and area_level >= game.uber_level and not label.startswith("Uber"):
                        label = "Uber " + label
                    run["label"] = label
                    eg["boss_attempts"] += 1
                    eg["bosses"].append(run)  # same object: deaths/time stay live
                    del eg["bosses"][:-KEEP_BOSSES]
                    events.append({"kind": "boss", "ts": ts, "zone": z["name"], "boss": label,
                                   "attempt": eg["boss_attempts"],
                                   "text": f"is fighting {label}"})
        elif z["kind"] == "subarea" and cur and prev and prev.get("id") == cur["id"]:
            cur["stint_start"] = ts                     # side area inside the run counts
            if z.get("label") and z["label"] not in cur["mechanics"]:
                cur["mechanics"].append(z["label"])     # e.g. an Expedition or Abyss side area
        elif z["kind"] in ("campaign", "league"):
            self._finish_run()
        # town / hideout: keep the run open (portal back expected)

        if not prev or prev.get("id") != area_id or prev.get("seed") != seed:
            if z["kind"] == "hideout":
                events.append({"kind": "zone", "ts": ts, "zone": "hideout",
                               "text": "went to their hideout"})
            elif z["kind"] not in RUN_KINDS:
                events.append({"kind": "zone", "ts": ts, "zone": z["name"],
                               "text": f"entered {z['name']}"})
        return events
