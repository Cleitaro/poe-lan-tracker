"""TV & race settings: defaults and validation.

Saved by the hub (in its state file) and pushed to every screen. Edited from the
desktop dashboard's gear (step 3). Anything missing or invalid falls back to the default.
"""
from __future__ import annotations

import copy

import games
import sounds as sounds_mod

SCENES = {
    "race": "The Race",
    "map": "World map",              # Path of Exile 2 only; lasts map.sec per act with players
    "endgame": "Endgame",
    "night": "The Night so far",
}

DEFAULTS: dict = {
    "game": "poe1",                  # which game this race is played in: "poe1" | "poe2"
    "tv": {
        # Played top to bottom, then repeat.
        "scenes": [
            {"id": "race", "on": True, "sec": 40},
            {"id": "map", "on": True, "sec": 20},     # sec unused, see "map" below
            {"id": "endgame", "on": True, "sec": 30},
            {"id": "night", "on": True, "sec": 20},
        ],
        "skip_empty": True,          # skip a scene nobody is in
    },
    "takeover": {
        "sec": 10,                   # how long a full-screen moment stays
        "boss_start": True,
        "boss_death": True,
        "map_death": True,
        "map_death_tier": 14,        # ...in a map of this tier or higher
        "act_first": True,           # first player to reach each act
        "levels_on": True,
        "levels": [90, 95, 100],
        "campaign_done": True,
        "every_death": False,        # noisy in the campaign
    },
    "ticker": {"count": 3},          # highlights at the bottom of the TV; 0 hides it
    "map": {
        "sec": 20,                   # world map: how long each act stays before the next one
        "notices": True,             # banners on the map: deaths, acts, records, bosses, levels
    },
    "clock": {
        # shared:   one race clock for everyone (splits = time since race start)
        # personal: each player's own clock, from their new character's Twilight Strand
        "mode": "shared",
        "pause_away": True,          # personal: don't count game closed / AFK / long silences
        "silence_min": 20,           # ...a silence longer than this stops the clock (minutes)
    },
    "sounds": sounds_mod.DEFAULTS,   # TV sounds per event (see sounds.py)
}


def _int(v, lo: int, hi: int, default: int) -> int:
    try:
        v = int(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _bool(v, default: bool) -> bool:
    return v if isinstance(v, bool) else default


def clean(raw: dict | None, known_sounds: set[str] | None = None) -> dict:
    """Return a complete, valid settings dict from whatever was sent or saved.

    known_sounds: sound ids in the library; an event set to anything else gets no sound.
    """
    raw = raw if isinstance(raw, dict) else {}
    out = copy.deepcopy(DEFAULTS)
    out["game"] = raw.get("game") if raw.get("game") in games.GAMES else DEFAULTS["game"]

    tv = raw.get("tv") if isinstance(raw.get("tv"), dict) else {}
    scenes, seen = [], set()
    for s in tv.get("scenes") or []:
        if isinstance(s, dict) and s.get("id") in SCENES and s["id"] not in seen:
            seen.add(s["id"])
            scenes.append({"id": s["id"], "on": _bool(s.get("on"), True),
                           "sec": _int(s.get("sec"), 5, 600, 30)})
    for d in DEFAULTS["tv"]["scenes"]:          # a scene left out keeps its default, at the end
        if d["id"] not in seen:
            scenes.append(dict(d))
    out["tv"]["scenes"] = scenes
    out["tv"]["skip_empty"] = _bool(tv.get("skip_empty"), True)

    tk = raw.get("takeover") if isinstance(raw.get("takeover"), dict) else {}
    d = DEFAULTS["takeover"]
    out["takeover"].update({
        "sec": _int(tk.get("sec"), 3, 60, d["sec"]),
        "map_death_tier": _int(tk.get("map_death_tier"), 1, 17, d["map_death_tier"]),
    })
    for key in ("boss_start", "boss_death", "map_death", "act_first", "levels_on",
                "campaign_done", "every_death"):
        out["takeover"][key] = _bool(tk.get(key), d[key])
    levels = tk.get("levels", d["levels"])
    if isinstance(levels, str):                 # "90, 95, 100" from the text field
        levels = [x for x in levels.replace(";", ",").split(",")]
    if isinstance(levels, list):
        out["takeover"]["levels"] = sorted({_int(x, 2, 100, 0) for x in levels if str(x).strip()} - {0})

    ck = raw.get("clock") if isinstance(raw.get("clock"), dict) else {}
    out["clock"] = {
        "mode": ck.get("mode") if ck.get("mode") in ("shared", "personal") else "shared",
        "pause_away": _bool(ck.get("pause_away"), True),
        "silence_min": _int(ck.get("silence_min"), 2, 240, 20),
    }

    tick = raw.get("ticker") if isinstance(raw.get("ticker"), dict) else {}
    out["ticker"]["count"] = _int(tick.get("count"), 0, 5, DEFAULTS["ticker"]["count"])
    wm = raw.get("map") if isinstance(raw.get("map"), dict) else {}
    out["map"]["sec"] = _int(wm.get("sec"), 5, 600, DEFAULTS["map"]["sec"])
    out["map"]["notices"] = _bool(wm.get("notices"), DEFAULTS["map"]["notices"])
    out["sounds"] = sounds_mod.clean(raw.get("sounds"), known_sounds)
    return out
