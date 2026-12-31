"""World maps: one picture per act, and where each zone is on it.

Everything is part of the tracker (committed, shipped in the release zip), in static/maps/:

    static/maps/poe2.json            the pins, the zones that aren't on the map, and the framing
    static/maps/poe2/act1.jpg ...    one screenshot of the game's world map per act

They are changed with the editor (/map/edit), which only works on a hub started with
--edit-maps, so nobody moves a pin during a race. Commit the folder afterwards.

Positions are fractions of the whole picture (0..1 from the top left corner), so they
survive another resolution or another framing. The framing ("crop") is the part of the
picture the screens show, [x, y, width], always of the same shape (RATIO) so that every
act looks alike: it leaves the game's own interface out.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

import games

log = logging.getLogger("maps")

GAMES = ("poe2",)                 # games with world maps
# Areas that have an icon on an act's map but aren't tied to an act in the game's data.
PLACES = {"poe2": {"2": ("Abyss_Intro", "Abyss_Hub")}}      # Lightless Passage, The Well of Souls
MAX_FILE = 5 * 1024 * 1024        # bytes per picture (the editor sends about 0.5 MB)
MIN_WIDTH = 800                   # px: smaller is unreadable full screen
MIN_CROP = 0.2                    # smallest framing, as a part of the picture's width
RATIO = 3310 / 1534               # shape of the framing: the game's map between its top and bottom bars


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) from a JPEG's header, or None if it isn't one."""
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker == 0xFF:                       # padding
            i += 1
            continue
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = int.from_bytes(data[i + 5:i + 7], "big"), int.from_bytes(data[i + 7:i + 9], "big")
            return (w, h) if w and h else None
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return None


def _num(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
        return None
    return float(v)


def clean_pin(v) -> list[float] | None:
    """[x, y] inside the picture, or None."""
    if not isinstance(v, (list, tuple)) or len(v) != 2:
        return None
    x, y = _num(v[0]), _num(v[1])
    if x is None or y is None or not (0 <= x <= 1 and 0 <= y <= 1):
        return None
    return [round(x, 4), round(y, 4)]


def clean_crop(v, size) -> list[float]:
    """A framing (always RATIO) that fits in the picture; anything invalid = the biggest one, centred."""
    w, h = size
    widest = min(1.0, h * RATIO / w)
    tall = w / RATIO / h                         # framing height = its width x this
    nums = [_num(n) for n in v] if isinstance(v, (list, tuple)) and len(v) == 3 else [None]
    if None in nums:
        cw = widest
        x, y = (1 - cw) / 2, (1 - cw * tall) / 2
    else:
        x, y, cw = nums
        cw = max(min(MIN_CROP, widest), min(widest, cw))
        x, y = max(0.0, min(1 - cw, x)), max(0.0, min(1 - cw * tall, y))
    return [round(x, 4), round(y, 4), round(cw, 4)]


class WorldMaps:
    def __init__(self, folder: Path, edit: bool = False):
        self.folder = folder
        self.edit = edit                         # hub started with --edit-maps
        self.maps: dict[str, dict] = {}          # game -> act ("1"..) -> {image, v, size, crop, pins, off}
        self.broken: set[str] = set()            # games whose file can't be read: never overwritten
        for g in GAMES:
            self.maps[g] = self._load(g)

    # ------------------------------------------------------------------ files
    def _load(self, game: str) -> dict:
        path = self.folder / f"{game}.json"
        if not path.is_file():
            return {}
        try:
            acts = json.loads(path.read_text(encoding="utf-8"))["acts"]
            return {str(a): self._clean(game, m) for a, m in acts.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            log.warning("could not read %s: %s", path, e)
            self.broken.add(game)
            return {}

    def _clean(self, game: str, m: dict) -> dict:
        out = {"image": None, "v": None, "size": None, "crop": None}
        name, size = m.get("image"), m.get("size")
        if (isinstance(name, str) and re.fullmatch(r"act\d+\.jpg", name) and (self.folder / game / name).is_file()
                and isinstance(size, list) and len(size) == 2 and all(isinstance(n, int) and n > 0 for n in size)):
            out.update(image=name, v=str(m.get("v") or ""), size=size, crop=clean_crop(m.get("crop"), size))
        pins = {str(z): clean_pin(p) for z, p in (m.get("pins") or {}).items()}
        out["pins"] = {z: p for z, p in pins.items() if p}
        out["off"] = [z for z in (m.get("off") or []) if isinstance(z, str) and z not in out["pins"]]
        return out

    def _save(self, game: str) -> None:
        order = {z: i for i, z in enumerate(games.get(game).zones)}
        acts = {}
        for a in sorted(self.maps[game], key=int):
            m = self.maps[game][a]
            by_zone = sorted(m["pins"], key=lambda z: (order.get(z, 999), z))
            acts[a] = {**m, "pins": {z: m["pins"][z] for z in by_zone},
                       "off": sorted(m["off"], key=lambda z: (order.get(z, 999), z))}
        text = json.dumps({"_comment": "World map pins, made with /map/edit (python hub.py --edit-maps).",
                           "acts": acts}, indent=1)
        # One line per pin: readable diffs.
        text = re.sub(r"\[\s+([-\d.,\s]+?)\s+\]", lambda g: "[" + re.sub(r"\s+", " ", g.group(1)) + "]", text)
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / f"{game}.json.tmp"
        tmp.write_text(text + "\n", encoding="utf-8", newline="\n")
        tmp.replace(self.folder / f"{game}.json")

    # ------------------------------------------------------------------ what the screens get
    @staticmethod
    def zones(game: str) -> dict[str, list[dict]]:
        """The places that can have a pin, per act. Trials and PLACES are optional: without a
        pin, a player in one stays where they were."""
        g = games.get(game)
        out = {str(a["act"]): [{"id": z["id"], "name": z["name"], "level": z["level"], "town": z["town"],
                                "optional": False} for z in a["zones"]] for a in g.layout}
        def add(act: str, zid: str, z: dict) -> None:
            if act in out:
                out[act].append({"id": zid, "name": z["name"], "level": z.get("level"), "town": False, "optional": True})
        for zid, z in g.extra.items():
            if z.get("kind") == "lab":
                add(str(z.get("act")), zid, z)
        for act, ids in PLACES.get(game, {}).items():
            for zid in ids:
                add(act, zid, g.lookup(zid))
        return out

    def listing(self) -> dict:
        return {"edit": self.edit, "max_file": MAX_FILE, "ratio": RATIO, "games": {g: {
            "name": games.get(g).name,
            "acts": [{"act": a["act"], "label": games.get(g).label(a["act"]), "zones": zones[str(a["act"])]}
                     for a in games.get(g).layout],
            "maps": self.maps[g],
        } for g in GAMES for zones in (self.zones(g),)}}

    # ------------------------------------------------------------------ where the players are
    def _pin(self, game: str, z: dict) -> tuple[int, str] | None:
        """(act, zone id) of the pin for this zone, or None if it isn't on a map."""
        for act, m in self.maps[game].items():
            if z["id"] in m["pins"]:
                return int(act), z["id"]
        if z.get("kind") in ("campaign", "town") and z.get("index", -1) >= 0:     # another layout of a pinned zone
            pins = self.maps[game].get(str(z["act"]), {}).get("pins", {})
            for other in games.get(game).zones.values():
                if other["act"] == z["act"] and other["index"] == z["index"] and other["id"] in pins:
                    return z["act"], other["id"]
        return None

    def _town(self, game: str, act: int) -> str | None:
        pins = self.maps[game].get(str(act), {}).get("pins", {})
        return next((z["id"] for z in games.get(game).zones.values()
                     if z["act"] == act and z["town"] and z["id"] in pins), None)

    def place(self, rec: dict) -> None:
        """Keep rec["map"], the player's place on the world map, up to date:

            {"act": 2, "zone": "G2_1", "here": True, "end": False}

        zone: the pin to show them at (None: nowhere known). here: False = they are somewhere
        that isn't on the map (hideout, trial, league area...), so this is where they were last;
        not known yet = the town of their furthest act. end: beyond the campaign, not on a map.
        Saved with the player, so a restart doesn't forget it.
        """
        st = rec.get("state") or {}
        game, z = st.get("game") or "poe1", st.get("zone")
        if game not in self.maps:
            rec["map"] = None
            return
        if not z:
            rec.setdefault("map", None)
            return
        g, reached = games.get(game), st.get("act_reached") or {}
        old = rec.get("map") if reached else None                  # nothing reached: a new character
        campaign = z.get("kind") in ("campaign", "town") and 1 <= z.get("act", 0) <= g.acts
        end = not campaign and (str(g.end) in reached or (z.get("kind") == "town" and z.get("act") == g.end))
        pin = None if end else self._pin(game, z)
        if pin:
            rec["map"] = {"act": pin[0], "zone": pin[1], "here": True, "end": False}
            return
        act = z["act"] if campaign else (old or {}).get("act") or max(
            (int(a) for a in reached if int(a) <= g.acts), default=1)
        zone = old["zone"] if old and old["act"] == act and old["zone"] else self._town(game, act)
        rec["map"] = {"act": act, "zone": zone, "here": False, "end": end}

    # ------------------------------------------------------------------ changes (editor)
    def _act(self, game: str, act: str) -> dict:
        """The act's map, made empty if needed. KeyError: no such game or act."""
        if game not in self.maps or act not in self.zones(game):
            raise KeyError(act)
        if game in self.broken:
            raise ValueError(f"static/maps/{game}.json can't be read: fix or delete it, then restart the hub.")
        return self.maps[game].get(act) or self._clean(game, {})

    def update(self, game: str, act: str, body: dict) -> None:
        """{pins?: {zone: [x, y] | "off" | null}, crop?: [x, y, w] | null}: only what is
        given changes. "off" = this zone isn't on the map; null = not placed; crop null = automatic."""
        m = self._act(game, act)
        pins, off = dict(m["pins"]), list(m["off"])
        known = {z["id"] for z in self.zones(game)[act]}
        changes = body.get("pins") or {}
        if not isinstance(changes, dict):
            raise ValueError("expected pins: {zone: [x, y]}")
        for zone, v in changes.items():
            if zone not in known:
                raise ValueError(f"No zone {zone} in this act.")
            pos = clean_pin(v)
            if pos is None and v not in (None, "off"):
                raise ValueError(f"Bad position for {zone}.")
            pins.pop(zone, None)
            off = [z for z in off if z != zone]
            if v == "off":
                off.append(zone)
            elif pos:
                pins[zone] = pos
        out = {**m, "pins": pins, "off": off}
        if "crop" in body:
            if not m["size"]:
                raise ValueError("Add the act's picture first.")
            out["crop"] = clean_crop(body["crop"], m["size"])
        self.maps[game][act] = out
        self._save(game)

    def set_image(self, game: str, act: str, data: bytes) -> None:
        """The act's picture (JPEG: the editor converts). Pins stay; the framing too, if the
        new picture has the same shape."""
        m = self._act(game, act)
        size = jpeg_size(data)
        if len(data) > MAX_FILE:
            raise ValueError("That picture is bigger than 5 MB: the limit.")
        if not size:
            raise ValueError("That file isn't a JPEG picture.")
        if size[0] < MIN_WIDTH:
            raise ValueError(f"That picture is only {size[0]} px wide: use a full-screen screenshot.")
        old = m["size"]
        same = old and abs(old[0] / old[1] - size[0] / size[1]) < 0.01
        name = f"act{act}.jpg"
        folder = self.folder / game
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / (name + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(folder / name)
        self.maps[game][act] = {**m, "image": name, "v": hashlib.sha1(data).hexdigest()[:8], "size": list(size),
                                "crop": clean_crop(m["crop"] if same else None, size)}
        self._save(game)
