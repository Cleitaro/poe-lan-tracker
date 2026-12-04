"""Game profiles: what differs between Path of Exile 1 and Path of Exile 2.

Everything that used to assume "10 acts, act 11 = endgame, the Twilight Strand" asks the
game profile instead:

    game.acts        number of act columns (splits, lanes, guide pages)
    game.end         the act number that means "endgame reached" (= acts + 1)
    game.end_after   the endgame only counts once this act has been reached
    game.start_zone  entering it again after progressing = a new character
    game.lookup(id)  zone info: {id, name, act, kind, waypoint, town, index, label?}
    game.map_tier(area_level)

The act structure comes from the data files (zones.json, zones_poe2.json), so a patch that
changes the PoE 2 campaign is a data refresh (tools/build_poe2_data.py), not a code change.
Unknown PoE 2 campaign areas still get their act from the id (G5_... = Act 5), so new acts
are followed from the first minute even before the refresh.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

DEFAULT = "poe1"


def base_dir() -> Path:
    # Works both from source and from a PyInstaller one-file build.
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def _load(name: str) -> dict:
    return json.loads((base_dir() / name).read_text(encoding="utf-8"))


def _steam(*parts: str) -> list[str]:
    roots = [r"C:\Program Files (x86)\Steam\steamapps\common", r"C:\Program Files\Steam\steamapps\common",
             r"D:\SteamLibrary\steamapps\common", r"E:\SteamLibrary\steamapps\common",
             os.path.expanduser("~/.steam/steam/steamapps/common")]
    return [os.path.join(r, *parts) for r in roots]


class Game:
    def __init__(self, gid: str, name: str, zones_file: str, endgame_file: str, mechanics_file: str,
                 start_zone: str, min_acts: int, log_paths: list[str],
                 end_kinds: tuple[str, ...] | None = None, uber_level: int | None = None,
                 tier_base: int = 67, tier_max: int = 17):
        self.id, self.name = gid, name
        data = _load(zones_file)
        self.layout: list[dict] = data["acts"]
        self.zones: dict[str, dict] = {}
        for act in self.layout:
            for i, z in enumerate(act["zones"]):
                self.zones[z["id"]] = {**z, "index": i}
        self.extra: dict[str, dict] = data.get("extra", {})
        self.endgame: dict[str, dict] = _load(endgame_file)
        self.mechanics: dict[str, str] = {k: v for k, v in _load(mechanics_file).items() if not k.startswith("_")}
        self.start_zone = start_zone
        self.acts = max(min_acts, max((a["act"] for a in self.layout), default=0))
        self.end = self.acts + 1
        self.end_after = int(data.get("end_after") or self.acts)
        self.labels = {a["act"]: (a.get("label") or f"Act {a['act']}", a.get("short") or f"A{a['act']}")
                       for a in self.layout}
        self.log_paths = log_paths
        self.end_kinds = end_kinds        # None: any endgame area counts (PoE 1); else only these kinds
        self.uber_level = uber_level      # boss arenas from this area level are "Uber" (PoE 1)
        self.tier_base, self.tier_max = tier_base, tier_max

    # ------------------------------------------------------------------ acts
    def label(self, act: int) -> str:
        """"Act 4", "Interludes" ..."""
        return self.labels.get(act, (f"Act {act}", ""))[0]

    def short(self, act: int) -> str:
        return self.labels.get(act, ("", f"A{act}"))[1]

    def zone_counts(self) -> dict[int, int]:
        return {a["act"]: len(a["zones"]) for a in self.layout}

    def profile(self) -> dict:
        """What the screens need to know about the game (sent in the full state)."""
        return {"id": self.id, "name": self.name, "acts": self.acts, "end": self.end,
                "labels": {str(a): self.label(a) for a in range(1, self.end)},
                "shorts": {str(a): self.short(a) for a in range(1, self.end)}}

    def map_tier(self, area_level: int) -> int | None:
        """Map / waystone tier from the area level (PoE 1: T1 = 68; PoE 2: T1 = 65)."""
        if area_level <= self.tier_base:
            return None
        return min(area_level - self.tier_base, self.tier_max)

    def counts_as_end(self, kind: str) -> bool:
        return self.end_kinds is None or kind in self.end_kinds

    # ------------------------------------------------------------------ zones
    def lookup(self, area_id: str, fallback_name: str | None = None) -> dict:
        """Return {id, name, act, kind, waypoint, town, index} for an area id.

        kind: campaign | town | map | boss | league | subarea | hideout | lab | other
        label: boss name or league mechanic when relevant
        act: 1..acts for the campaign, `end` for the endgame, 0 unknown.
        """
        z = self.zones.get(area_id)
        if z:
            return {**z, "kind": "town" if z["town"] else "campaign"}
        x = self.extra.get(area_id)
        if x:
            kind = x.get("kind") or ("lab" if "Labyrinth" in area_id else ("town" if x.get("town") else "other"))
            return {**x, "id": area_id, "kind": kind, "index": x.get("index", -1)}
        e = self.endgame.get(area_id)
        if e:
            return {"id": area_id, "name": e["name"], "act": self.end, "kind": e["kind"],
                    "label": e.get("label"), "unique": e.get("unique", False),
                    "waypoint": e["kind"] in ("town", "hideout"),
                    "town": e["kind"] in ("town", "hideout"), "index": -1}
        name = fallback_name or area_id
        guess = self._guess(area_id, name)
        if guess:
            return guess
        if re.search(r"hideout", area_id, re.I):
            return {"id": area_id, "name": name, "act": self.end, "kind": "hideout",
                    "waypoint": True, "town": True, "index": -1}
        if re.match(r"^Map", area_id, re.I):
            return {"id": area_id, "name": name, "act": self.end, "kind": "map",
                    "waypoint": False, "town": False, "index": -1}
        return {"id": area_id, "name": name, "act": 0, "kind": "other",
                "waypoint": False, "town": False, "index": -1}

    def _guess(self, area_id: str, name: str) -> dict | None:
        return None


class Poe2(Game):
    def _guess(self, area_id: str, name: str) -> dict | None:
        # A campaign area missing from the data (a new act before the data refresh):
        # G5_2 = Act 5. Shown as "Act 5 area" until the game says its name.
        m = re.match(r"^G(\d+)_(\w+)$", area_id)
        if m and not area_id.endswith("WorldMap"):
            act = int(m.group(1))
            town = "town" in m.group(2).lower()
            return {"id": area_id, "name": name if name != area_id else f"Act {act} {'town' if town else 'area'}",
                    "act": act, "kind": "town" if town else "campaign",
                    "waypoint": town, "town": town, "index": -1}
        return None


GAMES: dict[str, Game] = {
    "poe1": Game("poe1", "Path of Exile", "zones.json", "endgame.json", "mechanics.json",
                 start_zone="1_1_1", min_acts=10, uber_level=85,
                 log_paths=[r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile\logs\Client.txt",
                            r"C:\Program Files\Grinding Gear Games\Path of Exile\logs\Client.txt",
                            *_steam("Path of Exile", "logs", "Client.txt"),
                            r"C:\Program Files\Epic Games\PathOfExile\logs\Client.txt"]),
    "poe2": Poe2("poe2", "Path of Exile 2", "zones_poe2.json", "endgame_poe2.json", "mechanics_poe2.json",
                 # 1.0 has six acts: their columns exist from the start, and new act zones are
                 # placed by their id until the data is refreshed.
                 start_zone="G1_1", min_acts=6, end_kinds=("map", "boss"), tier_base=64, tier_max=16,
                 log_paths=[r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
                            r"C:\Program Files\Grinding Gear Games\Path of Exile 2\logs\Client.txt",
                            *_steam("Path of Exile 2", "logs", "Client.txt"),
                            r"C:\Program Files\Epic Games\PathOfExile2\logs\Client.txt"]),
}


def get(gid: str | None) -> Game:
    return GAMES.get(gid or DEFAULT) or GAMES[DEFAULT]


def detect(log_path: str | None, sample: bytes = b"") -> str:
    """Which game writes this log: from its folder, else from the area ids in it."""
    p = (log_path or "").replace("\\", "/").lower()
    if "path of exile 2" in p or "pathofexile2" in p:
        return "poe2"
    if sample:
        poe2 = len(re.findall(rb'area "(?:G\d+_|P\d+_|Map[A-Z])', sample))
        poe1 = len(re.findall(rb'area "(?:\d+_\d+_|MapWorlds)', sample))
        if poe2 > poe1:
            return "poe2"
    return "poe1"
