"""Regenerate the Path of Exile 2 data files from the game data export.

    python tools/build_poe2_data.py                 # downloads world_areas.json (needs internet)
    python tools/build_poe2_data.py world_areas.json

Source: https://github.com/repoe-fork/poe2 (data/world_areas.json), a community export of
the game files, refreshed after patches. Writes, next to hub.py:

    zones_poe2.json     campaign acts: zones in order (town first), levels, waypoints
    endgame_poe2.json   everything else, classified: map / boss / league / subarea / hideout

The act structure comes from the area ids, so whatever the game ships is picked up:
    G<n>_...    Act n (main campaign)
    P<n>_...    Interludes (Early Access only, gone in 1.0): one extra
                segment after the last main act, only while the game has no Act 5 yet
Run it again after a patch that adds or changes acts, maps or league areas.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/repoe-fork/poe2/master/data/world_areas.json"
OUT = Path(__file__).resolve().parent.parent

# Ascendancy trials and other side places inside the campaign: not lane steps.
TRIALS = {"G2_13", "G3_10", "G3_10_Airlock", "G4_4_3"}
SKIP_NAME = re.compile(r"^\[DNT|^NULL$")

# Pinnacle and boss arenas -> label shown on the dashboard (area name when not listed).
BOSS_LABELS = {
    "MapUberBoss_Monolith": "The Arbiter of Ash",
    "MapUberBoss_Divinity": "The Arbiter of Divinity",
    "MapUberBoss_Ritual": "The King in the Mists",
}
BOSS_RE = re.compile(r"^(MapUberBoss_|MapMothersoul_|Abyss_Boss|Abyss_Pinnacle|BreachDomain_|"
                     r"ChayulaLeague_TowerBoss|Delirium_HungerBoss|Delirium_Act1Town|RitualLeagueBoss|"
                     r"ExpeditionLeagueBoss|ExpeditionSubArea_\w+Boss)")
LEAGUE = [  # (id pattern, kind, label)
    (r"^Sanctum_", "league", "Trial of the Sekhemas"),
    (r"^IncursionTemple", "league", "Incursion"),            # Atziri's Temple
    (r"^ExpeditionLogBook_", "league", "Expedition"),
    (r"^ExpeditionSubArea_", "subarea", "Expedition"),
    (r"^Abyss_", "subarea", "Abyss"),
    (r"^Delirium_", "league", "Delirium"),
    (r"^ChayulaLeague", "league", "Breach"),
    (r"^Conquerors_", "league", "Conquerors"),               # 1.0 league: villages, castles (Act 1 on)
]


def natural(area_id: str):
    return [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", area_id)]


def build(areas: list[dict]) -> tuple[dict, dict]:
    areas = [a for a in areas if a.get("id") and not SKIP_NAME.search(a.get("name") or "")]
    main = {}       # act -> [area]
    inter = []      # interlude areas (P<n>_)
    rest = []
    for a in areas:
        if a["id"].endswith("_WorldMap") or a["id"] in TRIALS:
            continue
        if m := re.match(r"^G(\d+)_", a["id"]):
            main.setdefault(int(m.group(1)), []).append(a)
        elif re.match(r"^P\d+_", a["id"]):
            inter.append(a)
        else:
            rest.append(a)
    last_main = max(main) if main else 0

    def ordered(zs: list[dict]) -> list[dict]:
        towns = sorted((z for z in zs if z.get("is_town")), key=lambda z: natural(z["id"]))
        others = sorted((z for z in zs if not z.get("is_town")), key=lambda z: (z.get("area_level") or 0, natural(z["id"])))
        return towns + others

    def entry(z: dict, act: int) -> dict:
        return {"id": z["id"], "name": z["name"].strip(), "act": act, "level": z.get("area_level") or 0,
                "waypoint": bool(z.get("has_waypoint")), "town": bool(z.get("is_town"))}

    acts, extra = [], {}
    for n in sorted(main):
        zs, seen = [], {}
        for z in ordered(main[n]):
            base = re.sub(r"[a-z]$", "", z["id"])             # G2_3a, G2_3s: variants of G2_3
            name = z["name"].strip()
            if base != z["id"] and base in seen:
                extra[z["id"]] = {**entry(z, n), "kind": "campaign", "index": seen[base]}
                continue
            if name in [x["name"] for x in zs] and not z.get("is_town"):   # same place, other layout
                extra[z["id"]] = {**entry(z, n), "kind": "campaign",
                                  "index": next(i for i, x in enumerate(zs) if x["name"] == name)}
                continue
            seen[z["id"]] = len(zs)
            zs.append(entry(z, n))
        acts.append({"act": n, "label": f"Act {n}", "short": f"A{n}", "zones": zs})
    if inter and not main.get(last_main + 1):
        n = last_main + 1
        acts.append({"act": n, "label": "Interludes", "short": "INT",
                     "zones": [entry(z, n) for z in ordered(inter)]})
    for t in TRIALS:
        z = next((a for a in areas if a["id"] == t), None)
        if z:
            act = int(re.match(r"^G(\d+)_", t).group(1))
            extra[t] = {**entry(z, act), "kind": "lab"}

    endgame = {}
    for a in rest:
        aid, name = a["id"], (a.get("name") or a["id"]).strip()
        if aid in ("CharacterSelect", "CurrentTown") or re.match(r"^(Design|Programming|BossRush|EndgameDoodad)", aid):
            endgame[aid] = {"name": name, "kind": "other"}
        elif re.search(r"hideout", aid, re.I):
            endgame[aid] = {"name": name, "kind": "hideout"}
        elif a.get("is_town"):                                # the Ziggurat Refuge (G_Endgame_Town)
            endgame[aid] = {"name": name, "kind": "town"}
        elif BOSS_RE.match(aid):
            endgame[aid] = {"name": name, "kind": "boss", "label": BOSS_LABELS.get(aid, name)}
        elif any(re.match(p, aid) for p, _k, _l in LEAGUE):
            _p, kind, label = next(x for x in LEAGUE if re.match(x[0], aid))
            endgame[aid] = {"name": name, "kind": kind, "label": label}
        elif aid.startswith("Map"):
            e = {"name": name, "kind": "map"}
            if aid.startswith("MapUnique") or aid.startswith("Map_"):
                e["unique"] = True
            if aid in ("MapLeaguePortal", "MapVoidReliquary"):
                e = {"name": name, "kind": "other"}
            endgame[aid] = e
        else:
            endgame[aid] = {"name": name, "kind": "other"}
    zones = {
        "_comment": "Generated by tools/build_poe2_data.py from the repoe-fork/poe2 export. Do not edit by hand.",
        "acts": acts,
        "extra": extra,
        "end_after": last_main,       # the endgame counts once this act has been reached
    }
    return zones, endgame


def main(argv: list[str]) -> None:
    if argv:
        raw = json.loads(Path(argv[0]).read_text(encoding="utf-8"))
    else:
        print(f"Downloading {URL}")
        with urllib.request.urlopen(URL, timeout=60) as r:
            raw = json.loads(r.read().decode("utf-8"))
    areas = list(raw.values()) if isinstance(raw, dict) else raw
    zones, endgame = build(areas)
    (OUT / "zones_poe2.json").write_text(json.dumps(zones, indent=1, ensure_ascii=False), encoding="utf-8")
    (OUT / "endgame_poe2.json").write_text(json.dumps(endgame, indent=1, ensure_ascii=False), encoding="utf-8")
    for a in zones["acts"]:
        print(f"  {a['label']:<11} {len(a['zones']):>3} zones")
    print(f"  endgame: {len(endgame)} areas, endgame counts after Act {zones['end_after']}")


if __name__ == "__main__":
    main(sys.argv[1:])
