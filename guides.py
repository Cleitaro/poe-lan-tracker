"""Leveling guides: a few pictures (passive tree, gem links...) per act, in builds.

Each player can have several builds (e.g. a league starter and a backup) and follows one
of them: the viewer (/guide/<player>) shows that build's page for the act the player's
character has reached. The editor (/guide/edit) makes, copies, exports and imports builds.

Everything lives in one folder:

    guides/builds.json      the builds (captions, picture order) and who follows which
    guides/img/<hash>.png   the pictures (same picture twice = one file)

Copy that folder to another hub (e.g. the solo hub at home) to take every guide along,
or export one build as a .zip and import it elsewhere. The player name is the key, so
use the same name on both hubs (the agent remembers it).
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import time
import zipfile
from pathlib import Path

import games

MAX_FILE = 5 * 1024 * 1024        # bytes per picture
MAX_TOTAL = 200 * 1024 * 1024     # bytes for all pictures
MAX_IMPORT = 60 * 1024 * 1024     # bytes for an imported .zip
MAX_PER_ACT = 6
MAX_BUILDS = 10                   # per player
ACTS = [str(a) for a in range(1, 13)]   # PoE 1: 1-10; PoE 2: 1-6 (+ the Interludes in Early Access)
GAMES = ("poe1", "poe2")
CAPTION_LEN = 80
NAME_LEN = 60
IMG_NAME = re.compile(r"^[0-9a-f]{12}\.(png|jpg|webp|gif)$")
ZIP_FORMAT = "poe-lan-guide"


def sniff(data: bytes) -> str | None:
    """Picture type from its first bytes: .png / .jpg / .webp / .gif, or None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    return None


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "build"


def _name(v) -> str:
    return str(v or "").strip()[:NAME_LEN]


class Guides:
    def __init__(self, folder: Path):
        self.folder = folder
        self.img = folder / "img"
        self.builds: dict[str, dict] = {}
        self.active: dict[str, str] = {}      # player -> build id they follow
        self.load()

    # ------------------------------------------------------------------ files
    def load(self) -> None:
        try:
            raw = json.loads((self.folder / "builds.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = {}
        raw = raw if isinstance(raw, dict) else {}
        self.builds = {}
        for b in raw.get("builds") if isinstance(raw.get("builds"), list) else []:
            b = self._clean(b)
            if b and b["id"] not in self.builds:
                self.builds[b["id"]] = b
        act = raw.get("active") if isinstance(raw.get("active"), dict) else {}
        self.active = {p: i for p, i in act.items() if self.builds.get(i, {}).get("owner") == p}

    def save(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = self.folder / "builds.json.tmp"
        tmp.write_text(json.dumps({"version": 2, "builds": list(self.builds.values()), "active": self.active},
                                  indent=1), encoding="utf-8")
        tmp.replace(self.folder / "builds.json")

    def _has(self, name: str) -> bool:
        return bool(IMG_NAME.match(name)) and (self.img / name).is_file()

    def _clean_acts(self, acts_in) -> dict:
        acts_in = acts_in if isinstance(acts_in, dict) else {}
        acts = {}
        for a in ACTS:
            pics = []
            for p in acts_in.get(a) or []:
                if isinstance(p, dict) and isinstance(p.get("img"), str) and self._has(p["img"]):
                    pics.append({"img": p["img"], "caption": str(p.get("caption") or "").strip()[:CAPTION_LEN]})
            if pics:
                acts[a] = pics[:MAX_PER_ACT]
        return acts

    def _clean(self, b) -> dict | None:
        """A valid build, or None. Pictures whose file is gone are dropped."""
        if not isinstance(b, dict) or not _name(b.get("owner")):
            return None
        owner = _name(b["owner"])
        return {
            "id": str(b.get("id") or _slug(owner))[:90],
            "owner": owner,
            "game": b.get("game") if b.get("game") in GAMES else "poe1",   # its act pages are this game's
            "name": _name(b.get("name")) or f"{owner}'s leveling",
            "updated": float(b.get("updated") or time.time()),
            "acts": self._clean_acts(b.get("acts")),
        }

    def _gc(self) -> None:
        """Delete pictures no build uses any more."""
        used = {p["img"] for b in self.builds.values() for pics in b["acts"].values() for p in pics}
        if self.img.is_dir():
            for f in self.img.iterdir():
                if IMG_NAME.match(f.name) and f.name not in used:
                    f.unlink(missing_ok=True)

    def total(self) -> int:
        return sum(f.stat().st_size for f in self.img.iterdir() if f.is_file()) if self.img.is_dir() else 0

    def _store(self, data: bytes) -> str:
        """Save a checked picture; returns its file name."""
        ext = sniff(data[:16])
        if not ext:
            raise ValueError("That isn't a PNG, JPG, WebP or GIF picture.")
        if len(data) > MAX_FILE:
            raise ValueError(f"That picture is {len(data) / 1048576:.1f} MB: the limit is 5 MB.")
        name = hashlib.sha1(data).hexdigest()[:12] + ext
        if not (self.img / name).is_file():
            if self.total() + len(data) > MAX_TOTAL:
                raise ValueError("The guides are full (200 MB of pictures). Delete some first.")
            self.img.mkdir(parents=True, exist_ok=True)
            (self.img / name).write_bytes(data)
        return name

    # ------------------------------------------------------------------ queries
    def builds_of(self, player: str) -> list[dict]:
        return sorted((b for b in self.builds.values() if b["owner"] == player), key=lambda b: b["name"].lower())

    def build_for(self, player: str) -> dict | None:
        """The build a player follows: the one picked, else their first."""
        b = self.builds.get(self.active.get(player, ""))
        if b and b["owner"] == player:
            return b
        mine = self.builds_of(player)
        return mine[0] if mine else None

    def get(self, bid: str) -> dict:
        b = self.builds.get(bid)
        if b is None:
            raise KeyError(bid)
        return b

    def listing(self) -> dict:
        owners = {b["owner"] for b in self.builds.values()}
        return {
            "builds": sorted(self.builds.values(), key=lambda b: (b["owner"].lower(), b["name"].lower())),
            "active": {p: self.build_for(p)["id"] for p in owners},
            "total": self.total(),
            "limits": {"file": MAX_FILE, "total": MAX_TOTAL, "per_act": MAX_PER_ACT,
                       "builds": MAX_BUILDS, "import": MAX_IMPORT},
        }

    def path(self, name: str) -> Path | None:
        return self.img / name if self._has(name) else None

    # ------------------------------------------------------------------ builds
    def _unique_name(self, owner: str, name: str) -> str:
        taken = {b["name"].lower() for b in self.builds_of(owner)}
        out, n = name, 2
        while out.lower() in taken:
            suffix = f" ({n})"
            out, n = name[:NAME_LEN - len(suffix)] + suffix, n + 1
        return out

    def create(self, owner: str, name: str = "", copy_from: str | None = None, acts: dict | None = None,
               game: str = "poe1") -> dict:
        """A new build for `owner`: empty, a copy of another build (anyone's), or given pages.
        game: whose acts the pages follow (a copy keeps the original's game)."""
        owner = _name(owner)
        if not owner:
            raise ValueError("A player name is needed.")
        if len(self.builds_of(owner)) >= MAX_BUILDS:
            raise ValueError(f"{owner} already has {MAX_BUILDS} builds. Delete one first.")
        src = None
        if copy_from:
            src = self.builds.get(copy_from)
            if src is None:
                raise ValueError("The build to copy is gone.")
        name = _name(name) or (src["name"] if src else f"{owner}'s leveling")
        name = self._unique_name(owner, name)
        base = f"{_slug(owner)}-{_slug(name)}"
        bid, n = base, 2
        while bid in self.builds:
            bid, n = f"{base}-{n}", n + 1
        b = {"id": bid, "owner": owner, "name": name, "updated": time.time(),
             "game": src["game"] if src else (game if game in GAMES else "poe1"),
             "acts": json.loads(json.dumps(src["acts"])) if src else self._clean_acts(acts)}
        self.builds[bid] = b
        if owner not in self.active:
            self.active[owner] = bid
        self.save()
        return b

    def set_active(self, player: str, bid: str) -> None:
        b = self.get(bid)
        if b["owner"] != player:
            raise ValueError(f"That build belongs to {b['owner']}. Copy it for {player} first.")
        self.active[player] = bid
        self.save()

    def add_picture(self, bid: str, act: str, data: bytes, caption: str = "") -> str:
        """Store a picture at the end of an act's page. Raises ValueError for the user."""
        b = self.get(bid)
        act = str(act)
        acts = games.get(b["game"]).acts
        if not act.isdigit() or not 1 <= int(act) <= acts:
            raise ValueError(f"Pages go from Act 1 to Act {acts}.")
        if not data:
            raise ValueError("The picture is empty.")
        if len(b["acts"].get(act, [])) >= MAX_PER_ACT:
            raise ValueError(f"Act {act} already has {MAX_PER_ACT} pictures. Delete one first.")
        name = self._store(data)
        b["acts"].setdefault(act, []).append({"img": name, "caption": str(caption or "").strip()[:CAPTION_LEN]})
        b["updated"] = time.time()
        self.save()
        return name

    def update(self, bid: str, body: dict) -> dict:
        """Rename the build and/or replace its pages (captions, order, deletions).

        body: {"name"?: str, "acts"?: {"3": [{"img", "caption"}], ...}}. Only pictures
        already stored can be listed; an act left out of "acts" is emptied.
        """
        b = self.get(bid)
        if isinstance(body.get("name"), str) and _name(body["name"]) and _name(body["name"]) != b["name"]:
            b["name"] = self._unique_name(b["owner"], _name(body["name"]))
        if isinstance(body.get("acts"), dict):
            b["acts"] = self._clean_acts(body["acts"])
        b["updated"] = time.time()
        self.save()
        self._gc()
        return b

    def delete(self, bid: str) -> None:
        b = self.get(bid)
        del self.builds[bid]
        if self.active.get(b["owner"]) == bid:
            del self.active[b["owner"]]
            rest = self.builds_of(b["owner"])
            if rest:
                self.active[b["owner"]] = rest[0]["id"]
        self.save()
        self._gc()

    # ------------------------------------------------------------------ export / import
    def export(self, bid: str) -> bytes:
        """The build as a .zip: build.json + img/<pictures>."""
        b = self.get(bid)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:     # pictures are compressed already
            z.writestr("build.json", json.dumps({"format": ZIP_FORMAT, "version": 1, "name": b["name"],
                                                 "from": b["owner"], "game": b["game"], "acts": b["acts"]}, indent=1))
            for name in {p["img"] for pics in b["acts"].values() for p in pics}:
                z.write(self.img / name, f"img/{name}")
        return buf.getvalue()

    def import_zip(self, owner: str, data: bytes) -> dict:
        """A new build for `owner` from an exported .zip. Raises ValueError for the user."""
        if len(data) > MAX_IMPORT:
            raise ValueError("That file is bigger than 60 MB.")
        if len(self.builds_of(_name(owner))) >= MAX_BUILDS:
            raise ValueError(f"{_name(owner)} already has {MAX_BUILDS} builds. Delete one first.")
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
            info = z.getinfo("build.json")
            if info.file_size > 1024 * 1024:
                raise ValueError
            meta = json.loads(z.read(info))
            if not isinstance(meta, dict) or meta.get("format") != ZIP_FORMAT:
                raise ValueError
        except (zipfile.BadZipFile, KeyError, ValueError, UnicodeDecodeError):
            raise ValueError("That isn't a guide exported from the tracker (.zip with build.json).")
        acts_in = meta.get("acts") if isinstance(meta.get("acts"), dict) else {}
        stored, acts = {}, {}
        for a in ACTS:
            for p in (acts_in.get(a) or [])[:MAX_PER_ACT]:
                img = p.get("img") if isinstance(p, dict) else None
                if not isinstance(img, str) or not IMG_NAME.match(img):
                    continue
                if img not in stored:
                    try:
                        m = z.getinfo(f"img/{img}")
                    except KeyError:
                        continue
                    if m.file_size > MAX_FILE:                 # checked before reading (no zip bombs)
                        continue
                    try:
                        stored[img] = self._store(z.read(m))
                    except ValueError as e:
                        if "full" in str(e):
                            raise
                        continue
                acts.setdefault(a, []).append({"img": stored[img], "caption": p.get("caption", "")})
        if not acts:
            raise ValueError("That guide has no pictures.")
        try:
            return self.create(owner, _name(meta.get("name")) or "Imported build", acts=acts,
                               game=meta.get("game") or "poe1")
        finally:
            self._gc()            # pictures stored for nothing if it failed
