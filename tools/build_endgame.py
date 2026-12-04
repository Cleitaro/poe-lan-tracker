"""Regenerate endgame.json (all non-campaign areas, classified) from RePoE's world_areas.json.

Source: https://github.com/repoe-fork/repoe-fork.github.io  (data/world_areas.json)

Usage:
    python tools/build_endgame.py path/to/world_areas.json
"""
import json
import re
import sys
from pathlib import Path

# Pinnacle / boss arenas -> display label
BOSSES = {
    "AtlasExilesBoss1": "Baran", "AtlasExilesBoss1Uber": "Baran",
    "AtlasExilesBoss2": "Veritania", "AtlasExilesBoss2Uber": "Veritania",
    "AtlasExilesBoss3": "Al-Hezmin", "AtlasExilesBoss3Uber": "Al-Hezmin",
    "AtlasExilesBoss4": "Drox", "AtlasExilesBoss4Uber": "Drox",
    "AtlasExilesBoss5": "Sirus",
    "MapWorldsShapersRealm": "The Shaper", "MapAtlasShapersRealm": "The Shaper",
    "MapWorldsElderArena": "The Elder", "MapWorldsElderArenaUber": "Uber Elder",
    "MavenBoss": "The Maven", "MavenHub": "Maven Invitation",
    "MapWorldsPrimordialBoss1": "The Infinite Hunger",
    "MapWorldsPrimordialBoss2": "The Black Star",
    "MapWorldsPrimordialBoss3": "The Eater of Worlds",
    "MapWorldsPrimordialBoss4": "The Searing Exarch",
    "MapAtziri1": "Atziri", "MapAtziri2": "Uber Atziri",
    "MapWorldsChimera": "Guardian: Chimera", "MapWorldsHydra": "Guardian: Hydra",
    "MapWorldsMinotaur": "Guardian: Minotaur", "MapWorldsPhoenix": "Guardian: Phoenix",
    "MapWorldsHarbingerUber": "Harbinger",
    "MapWorldsUltimatumBossArena": "The Trialmaster",
    "BetrayalMastermindFight": "Catarina",
    "DelveBossLich": "Kurgal", "DelveBossProtoVaal": "Aul", "DelveBossVaal": "Vaal Omnitect",
    "HarvestLeagueBoss": "Oshabi",
    "ExpeditionArenaOlroth": "Olroth", "ExpeditionArenaUhtred": "Uhtred",
    "3_TalismanBoss": "Wolven King", "3_ProphecyBoss": "The Pale Council",
    "AbyssLeagueBoss3": None, "AzmeriLeagueBoss": None, "FaridunLeagueBoss": None,
    "ChayulaLeagueTowerBoss": None, "CrucibleLeagueAreaUber": None,
    "MapWorldsMemoryBoss1": None, "MapWorldsMemoryBoss2": None, "MapWorldsMemoryBoss3": None,
    "MapWorldsMemoryBoss1_Uber": None, "MapWorldsMemoryBoss2_Uber": None,
    "MapWorldsMemoryBoss3_Uber": None,
}
BOSS_PATTERNS = [r"^BreachBoss", r"^BestiaryLeague_"]

TOWN_IDS = {"Menagerie_Hub", "Metamorphosis_Hub", "KalguuranSettlersLeague", "HeistHub", "HeistHubEndless", "Delve_Hub", "Delve_Endless"}

LEAGUE_GROUPS = [
    (r"^Delve", "Delve"),
    (r"^Heist", "Heist"),
    (r"Labyrinth", "Labyrinth"),
    (r"^Sanctum", "Sanctum"),
    (r"^Incursion", "Temple"),
    (r"^Expedition", "Logbook"),
    (r"^Betrayal", "Syndicate"),
    (r"^LegionLeague", "Legion"),
    (r"^Lake", "Kalandra"),
    (r"^Synthesis|SynthesisedWorld", "Memories"),
    (r"^MapWorldsMemory(Tear|Vault)", "Memories"),
    (r"^AfflictionTown", "Simulacrum"),
    (r"^Harvest", "Harvest"),
    (r"^Azmeri", "Wildwood"),
    (r"^ChayulaLeague", "Breach"),
    (r"^Crucible", "Crucible"),
    (r"Reliquary|Treasury|^Uber\w+Vault", "Reliquary"),
    (r"^Menagerie", "Bestiary"),
]
SUBAREA = [r"SideArea", r"^AbyssLeague", r"^EndGame_Labyrinth_trials", r"_Labyrinth_trials"]
SKIP = [r"^(1|2)_\d+_", r"^ffa", r"^pvp", r"^ctf", r"^Descent", r"Test", r"^NULL$", r"^MapEndless",
        r"^EndlessLedge"]


def classify(aid: str, a: dict) -> dict | None:
    if any(re.search(p, aid) for p in SKIP):
        return None
    name = a["name"] or aid
    e = {"name": name}
    if aid in BOSSES or any(re.search(p, aid) for p in BOSS_PATTERNS):
        e.update(kind="boss", label=BOSSES.get(aid) or name)
    elif a["is_town"] or aid in TOWN_IDS:
        e.update(kind="town")
    elif aid.startswith(("Hideout", "GuildHideout", "PersonalHideout")):
        e.update(kind="hideout")
    elif any(re.search(p, aid) for p in SUBAREA):
        e.update(kind="subarea")
    elif aid.startswith(("MapWorlds", "MapAtlas", "MapTier", "Map2Tier")):
        e.update(kind="map")
        if "unique_map" in a["tags"]:
            e["unique"] = True
    else:
        for pat, group in LEAGUE_GROUPS:
            if re.search(pat, aid):
                e.update(kind="league", label=group)
                break
        else:
            e.update(kind="other")
    return e


def main(src: str) -> None:
    areas = json.loads(Path(src).read_text(encoding="utf-8"))
    out = {}
    for aid, a in areas.items():
        e = classify(aid, a)
        if e:
            out[aid] = e
    dst = Path(__file__).resolve().parent.parent / "endgame.json"
    dst.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    kinds = {}
    for e in out.values():
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    print(f"wrote {dst}: {len(out)} areas {kinds}")


if __name__ == "__main__":
    main(sys.argv[1])
