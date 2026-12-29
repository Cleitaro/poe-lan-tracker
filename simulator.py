"""Write a fake Client.txt for testing without the game.

    python simulator.py --out sim/kolby.txt --name Kolby --cls Witch --speed 20
    python simulator.py --out sim/ash.txt --name Ash --cls Necromancer --endgame   # start mapping

--endgame back-fills a finished campaign with past timestamps, then loops maps,
bosses and league content in real time.
"""
from __future__ import annotations

import argparse
import hashlib
import random
import time
from datetime import datetime
from pathlib import Path

import games

# What a simulated night looks like in each game (area ids from the data files).
_P1, _P2 = games.get("poe1"), games.get("poe2")
_T17 = ["MapWorldsAbomination", "MapWorldsCitadel", "MapWorldsFortress", "MapWorldsSanctuary", "MapWorldsZiggurat"]
PROFILES = {
    "poe1": {
        "maps": sorted(k for k, e in _P1.endgame.items() if e["kind"] == "map" and k.startswith("MapWorlds")
                       and not e.get("unique") and k not in _T17 and "Harbinger" not in k),
        "top_maps": _T17, "max_tier": 17,
        "bosses": ["AtlasExilesBoss5", "MapWorldsShapersRealm", "MapWorldsElderArena", "MavenBoss",
                   "MapWorldsPrimordialBoss3", "MapWorldsPrimordialBoss4", "AtlasExilesBoss1", "MapWorldsHydra"],
        "boss_levels": (84, 85),
        "league": ["Delve_Main", "HeistDungeon9", "Incursion_Temple10", "AfflictionTown4", "SanctumFoyer_1_1"],
        "npcs": ["Einhar, Beastmaster: Haha! Bring them to me!", "Alva, Master Explorer: Here we go.",
                 "Jun, Veiled Master: The Syndicate are here.", "Strange Voice: You wish to see more?",
                 "Sister Cassia: The oils... they're here!", "Niko, Master of the Depths: Voltaxic!"],
        "side": "MapSideArea3_4", "hideout": ("HideoutBeach", 68), "end_town": ("2_11_endgame_town", 69),
    },
    "poe2": {
        "maps": sorted(k for k, e in _P2.endgame.items() if e["kind"] == "map" and not e.get("unique")
                       and not k.startswith("MapPrecursorTower")),
        "top_maps": None, "max_tier": 16,
        "bosses": ["MapUberBoss_Monolith", "MapUberBoss_IronCitadel", "MapUberBoss_CopperCitadel",
                   "MapUberBoss_StoneCitadel", "MapUberBoss_Ritual", "MapUberBoss_Delirium"],
        "boss_levels": (79, 80),
        "league": ["Sanctum_1", "ChayulaLeague", "ExpeditionLogBook_Atoll", "Delirium_Act3Town",
                   "Conquerors_Village_Offense_Endgame"],
        "npcs": ["Rog, the Dealer: Let's see what you've got.", "Tujen, the Haggler: Everything has a price!",
                 "Dannig, Warrior Skald: The Kalguur remember.", "Gwennen, the Gambler: Feeling lucky?"],
        "side": "ExpeditionSubArea_Cavern", "hideout": ("MapHideoutCanal_Claimable", 65), "end_town": None,
    },
}


def campaign_route(game: games.Game) -> list[dict]:
    out = []
    for act in game.layout:
        zs = list(act["zones"])
        if act["act"] == 1:   # a new character starts in the first zone, then the town
            zs.sort(key=lambda z: z["id"] != game.start_zone)
        out.extend(zs)
    return out


class Sim:
    def __init__(self, a):
        self.a = a
        self.game = games.get(a.game)
        self.p = PROFILES[self.game.id]
        self.rng = random.Random(a.rng)      # route and pace: the same for a party with the same --rng
        self.own = random.Random(None if a.rng is None else f"{a.name}:{a.rng}")   # level-ups, deaths
        self.path = Path(a.out)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.level = 1
        self.visits: dict[str, int] = {}

    # ---------------------------------------------------------------- output
    def write(self, level: str, msg: str, ts: float | None = None, party: bool = False) -> None:
        stamp = datetime.fromtimestamp(ts or time.time()).strftime("%Y/%m/%d %H:%M:%S")
        line = f"{stamp} {int(time.monotonic() * 1000)} cffb0734 [{level} Client 4242] {msg}\n"
        targets = [self.path]
        # Worst case for character detection: our level-ups/deaths also show up in a
        # party member's log (some of the time).
        if party and self.a.party_log and self.own.random() < self.a.party_rate:
            targets.append(Path(self.a.party_log))
        for path in targets:
            with path.open("a", encoding="utf-8") as f:
                f.write(line)

    def seed(self, area: str) -> int:
        n = self.visits.get(area, 0)
        self.visits[area] = n + 1
        h = hashlib.sha1(f"{self.a.group}:{area}:{n}".encode()).hexdigest()
        return int(h[:8], 16) | 2

    def gen(self, area: str, level: int, seed: int | None = None, ts: float | None = None) -> int:
        town = area.endswith("town") or area.startswith("Hideout")
        seed = seed if seed is not None else (1 if town else self.seed(area))
        self.write("INFO", "Connecting to instance server at 10.0.0.1:6112", ts)
        self.write("DEBUG", f'Generating level {level} area "{area}" with seed {seed}', ts)
        return seed

    def level_up(self, ts: float | None = None, party: bool = True) -> None:
        if self.level < 100:
            self.level += 1
            self.write("INFO", f": {self.a.name} ({self.a.cls}) is now level {self.level}", ts, party=party)

    def die(self) -> None:
        self.write("INFO", f": {self.a.name} has been slain.", party=True)

    def wait(self, seconds: float) -> None:
        time.sleep(seconds / self.a.speed)

    # ---------------------------------------------------------------- campaign
    def campaign(self) -> None:
        r = campaign_route(self.game)[self.a.start_zone:]
        self.level = max(1, r[0]["level"] - 1) if self.a.start_zone else 1
        if self.a.start_zone:   # started earlier: the character's first steps, in the past
            self.gen(self.game.start_zone, 1, ts=time.time() - self.a.start_zone * 70 / self.a.speed)
            self.level -= 1                      # alone at first: the last level-up before grouping
            self.level_up(ts=time.time() - 1, party=False)
        for i, z in enumerate(r):
            if self.a.afk_after and i == self.a.afk_after:
                self.afk_break()
            self.gen(z["id"], z["level"])
            stay = self.rng.uniform(25, 110) * (0.33 if z.get("town") else 1)
            steps = max(1, int(stay / 8))
            for _ in range(steps):
                self.wait(stay / steps)
                if self.level < z["level"] + 1 and self.own.random() < 0.35:
                    self.level_up()
            if not z.get("town") and self.own.random() < self.a.death_rate:
                self.die()

    def backfill_campaign(self) -> None:
        """Pretend the campaign was done earlier today (past timestamps)."""
        now = time.time()
        acts = self.game.layout
        spans = [120 + self.rng.uniform(900, 1500) for _ in acts]
        start = now - sum(spans) - 600            # the whole campaign ends ~10 min ago
        self.gen(self.game.start_zone, 1, ts=start)
        t = start
        for act in acts:
            town, field = act["zones"][0], act["zones"][-1]
            span = spans[act["act"] - 1]
            t += 60
            self.gen(town["id"], town["level"], ts=t)
            t += 60
            self.gen(field["id"], field["level"], ts=t)   # time "in the acts"
            t += span - 120
            while self.level < field["level"]:
                self.level_up(ts=t - self.rng.uniform(0, 800))
        town = self.p["end_town"] or self.p["hideout"]
        self.gen(town[0], town[1], ts=now - 30)
        while self.level < self.a.endgame_level:
            self.level_up(ts=now - 60)

    # ---------------------------------------------------------------- endgame
    def map_run(self, tier: int) -> None:
        p, base = self.p, self.game.tier_base
        area = self.rng.choice(p["maps"] if tier < 17 or not p["top_maps"] else p["top_maps"])
        seed = self.gen(area, base + tier)
        hideout = p["hideout"]
        portals = self.rng.choice([0, 0, 1, 2])
        for i in range(portals + 1):
            stay = self.rng.uniform(60, 150)
            if self.rng.random() < 0.4:
                self.write("INFO", self.rng.choice(p["npcs"]))
            self.wait(stay)
            if self.rng.random() < 0.25:                 # side area (vaal side area, expedition cache…)
                self.gen(p["side"], base + tier)
                self.wait(30)
                self.gen(area, base + tier, seed)
            if self.own.random() < self.a.death_rate * 1.5:
                self.die()
            if self.own.random() < 0.3:
                self.level_up()
            if i < portals:
                self.gen(*hideout)
                self.wait(20)
                self.gen(area, base + tier, seed)

    def endgame(self) -> None:
        p = self.p
        self.gen(*p["hideout"])
        tier = self.rng.randint(1, 4) if not self.a.endgame else self.rng.randint(8, 12)
        n = 0
        while True:
            self.map_run(tier)
            self.gen(*p["hideout"])
            self.wait(self.rng.uniform(15, 45))
            n += 1
            if self.rng.random() < 0.5:
                tier = min(p["max_tier"], tier + 1)
            if n % 5 == 0:
                boss = self.rng.choice(p["bosses"])
                lo, hi = p["boss_levels"]
                self.gen(boss, lo if self.rng.random() < 0.8 else hi)
                for _ in range(self.rng.randint(0, 3)):
                    self.wait(40)
                    self.die()
                self.wait(self.rng.uniform(60, 180))
                self.gen(*p["hideout"])
            elif n % 4 == 0:
                self.gen(self.rng.choice(p["league"]), self.game.tier_base + tier)
                self.wait(self.rng.uniform(120, 300))
                self.gen(*p["hideout"])

    def afk_break(self) -> None:
        self.write("INFO", ': AFK mode is now ON. Autoreply "This player is AFK."')
        self.wait(self.a.afk_sec)
        self.write("INFO", ": AFK mode is now OFF.")

    def run(self) -> None:
        if self.a.delay:
            time.sleep(self.a.delay)              # joins late (real seconds)
        stamp = datetime.now().strftime("%Y/%m/%d %H:%M:%S")
        with self.path.open("a", encoding="utf-8") as f:
            f.write(f"{stamp} ***** LOG FILE OPENING *****\n")
        if self.a.endgame:
            self.backfill_campaign()
        else:
            self.campaign()
            if self.p["end_town"]:
                self.gen(*self.p["end_town"])
                self.wait(30)
        self.endgame()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--cls", default="Marauder")
    ap.add_argument("--game", choices=list(games.GAMES), default="poe1")
    ap.add_argument("--speed", type=float, default=10, help="time compression factor")
    ap.add_argument("--start-zone", type=int, default=0, help="campaign route index to start at")
    ap.add_argument("--endgame", action="store_true", help="skip to mapping (campaign back-filled)")
    ap.add_argument("--endgame-level", type=int, default=82)
    ap.add_argument("--rng", type=int, default=None, help="random seed (same seed = same pace)")
    ap.add_argument("--group", default=None, help="same group = same instance seeds (partied)")
    ap.add_argument("--death-rate", type=float, default=0.05)
    ap.add_argument("--delay", type=float, default=0, help="start this many real seconds late")
    ap.add_argument("--afk-after", type=int, default=0, help="go AFK after this many zones")
    ap.add_argument("--afk-sec", type=float, default=600, help="AFK duration (game seconds)")
    ap.add_argument("--party-log", help="also write our level-ups/deaths into this log (teammate)")
    ap.add_argument("--party-rate", type=float, default=0.7)
    a = ap.parse_args()
    a.group = a.group or a.name
    Sim(a).run()


if __name__ == "__main__":
    main()
