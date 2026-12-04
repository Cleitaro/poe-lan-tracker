"""Path of Exile 2: game profile, zones, the parser on PoE 2 logs, the race by game.

    python -m unittest discover -s tests -v
"""
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import games  # noqa: E402
import race as race_mod  # noqa: E402
import settings as settings_mod  # noqa: E402
import sounds as sounds_mod  # noqa: E402
from logparse import Tracker  # noqa: E402
from moments import RaceRules  # noqa: E402

POE2 = games.get("poe2")


def L(t, msg, lv="INFO", day="2026/12/11"):
    return f"{day} {t} 1 cffb0734 [{lv} Client 42] {msg}"


def gen(t, area, level=1, seed=5, day="2026/12/11"):
    return L(t, f'Generating level {level} area "{area}" with seed {seed}', "DEBUG", day)


def feed(tr, lines):
    evs = []
    for x in lines:
        evs += tr.feed(x)
    return evs


class ProfileTest(unittest.TestCase):
    def test_acts(self):
        p1 = games.get("poe1")
        self.assertEqual((p1.acts, p1.end, p1.end_after, p1.start_zone), (10, 11, 10, "1_1_1"))
        # 1.0 has six acts: their columns exist even while the data has four + Interludes.
        self.assertGreaterEqual(POE2.acts, 6)
        self.assertEqual(POE2.end, POE2.acts + 1)
        self.assertEqual(POE2.start_zone, "G1_1")
        self.assertEqual(POE2.label(1), "Act 1")
        self.assertEqual(games.get(None).id, "poe1")
        self.assertEqual(games.get("nope").id, "poe1")
        prof = POE2.profile()
        self.assertEqual(prof["end"], POE2.end)
        self.assertEqual(len(prof["labels"]), POE2.acts)

    def test_zones(self):
        z = POE2.lookup("G1_1")
        self.assertEqual((z["name"], z["act"], z["kind"]), ("The Riverbank", 1, "campaign"))
        self.assertEqual(POE2.lookup("G1_town")["kind"], "town")
        self.assertEqual(POE2.lookup("G2_3a")["index"], POE2.lookup("G2_3")["index"])   # same place
        self.assertEqual(POE2.lookup("G2_13")["kind"], "lab")                           # ascendancy trial
        # A new act before the data refresh: placed by its id.
        z = POE2.lookup("G5_2")
        self.assertEqual((z["act"], z["kind"], z["name"]), (5, "campaign", "Act 5 area"))
        self.assertEqual(POE2.lookup("G6_town")["kind"], "town")
        m = POE2.lookup("MapBackwash")
        self.assertEqual((m["kind"], m["act"]), ("map", POE2.end))
        b = POE2.lookup("MapUberBoss_Monolith")
        self.assertEqual((b["kind"], b["label"]), ("boss", "The Arbiter of Ash"))
        self.assertEqual(POE2.lookup("MapHideoutShoreline_Claimable")["kind"], "hideout")
        self.assertEqual(POE2.lookup("ExpeditionSubArea_Cavern")["label"], "Expedition")
        # Seen in a real 0.5 log: the endgame town, the Incursion temple, an Act 2 area
        # removed by a patch (still placed in Act 2 by its id).
        self.assertEqual(POE2.lookup("G_Endgame_Town")["kind"], "town")
        self.assertEqual(POE2.lookup("IncursionTemple")["label"], "Incursion")
        self.assertEqual(POE2.lookup("G2_12_1")["act"], 2)
        # PoE 1 ids aren't PoE 2 zones, and the other way round.
        self.assertEqual(POE2.lookup("1_1_1")["act"], 0)
        self.assertEqual(games.get("poe1").lookup("G1_1")["act"], 0)

    def test_tiers(self):
        self.assertEqual([POE2.map_tier(x) for x in (64, 65, 70, 80, 82)], [None, 1, 6, 16, 16])
        p1 = games.get("poe1")
        self.assertEqual([p1.map_tier(x) for x in (67, 68, 83, 90)], [None, 1, 16, 17])

    def test_detect(self):
        self.assertEqual(games.detect(r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2\logs\Client.txt"), "poe2")
        self.assertEqual(games.detect(r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile\logs\Client.txt"), "poe1")
        self.assertEqual(games.detect("D:/logs/Client.txt", b'area "G1_1" ... area "G1_town"'), "poe2")
        self.assertEqual(games.detect("D:/logs/Client.txt", b'area "1_1_1" ... area "1_1_town"'), "poe1")


class Poe2ParserTest(unittest.TestCase):
    def test_campaign_to_endgame(self):
        tr = Tracker("Kolby", "poe2")
        self.assertEqual(tr.state["game"], "poe2")
        evs = feed(tr, [
            gen("20:00:00", "G1_1", 1),
            L("20:01:00", ": Kolby (Witch) is now level 2"),
            gen("20:10:00", "G1_town", 15),
            gen("21:00:00", "G2_1", 16),
            gen("22:00:00", "G3_1", 33),
            gen("23:00:00", "G4_1_1", 46),
            gen("23:10:00", "MapHideoutShoreline_Claimable", 46),   # a hideout in Act 4: not the endgame
            gen("23:30:00", "P1_1", 54),
            L("23:31:00", ": Kolby has been slain."),
            gen("23:40:00", "G_Endgame_Town", 65),                  # the Ziggurat Refuge: not yet
            gen("23:50:00", "MapBackwash", 65),
        ])
        acts = [e for e in evs if e["kind"] == "act"]
        self.assertEqual([e["act"] for e in acts], [1, 2, 3, 4, 5, POE2.end])
        self.assertEqual(acts[1]["text"], "finished Act 1")
        self.assertEqual(acts[4]["text"], "finished Act 4")
        self.assertEqual(acts[-1]["text"], "finished the campaign")
        self.assertEqual(acts[-1]["done"], 5)
        self.assertIsNotNone(tr.state["clock"]["start"])
        death = next(e for e in evs if e["kind"] == "death")
        self.assertIn("Interludes", death["text"])
        m = next(e for e in evs if e["kind"] == "map")
        self.assertEqual((m["tier"], m["text"]), (1, "started T1 Backwash"))

    def test_new_act_before_the_data_refresh(self):
        tr = Tracker("Kolby", "poe2")
        evs = feed(tr, [gen("20:00:00", "G1_1"), gen("20:30:00", "G4_1_1", 46),
                        gen("21:00:00", "G5_1", 55), gen("22:00:00", "G6_2", 62),
                        gen("23:00:00", "MapBackwash", 65)])
        self.assertEqual([e["act"] for e in evs if e["kind"] == "act"], [1, 4, 5, 6, POE2.end])
        self.assertEqual(tr.state["zone"]["act"], POE2.end)

    def test_new_character_and_bosses(self):
        tr = Tracker("Kolby", "poe2")
        evs = feed(tr, [gen("20:00:00", "G1_1"), gen("21:00:00", "G2_1", 16),
                        gen("21:30:00", "G1_1", 1)])                   # Riverbank again
        self.assertIn("reset", [e["kind"] for e in evs])
        self.assertEqual(list(tr.state["act_reached"]), ["1"])
        tr = Tracker("Kolby", "poe2")
        evs = feed(tr, [gen("20:00:00", "G1_1"), gen("20:30:00", "G4_1_1", 46), gen("21:00:00", "P1_1", 54),
                        gen("22:00:00", "MapUberBoss_Monolith", 74)])
        boss = next(e for e in evs if e["kind"] == "boss")
        self.assertEqual(boss["boss"], "The Arbiter of Ash")             # no PoE 1 "Uber" prefix
        # Side areas inside a map add their mechanic to the run.
        tr = Tracker("Kolby", "poe2")
        feed(tr, [gen("20:00:00", "G1_1"), gen("20:30:00", "G4_1_1", 46), gen("21:00:00", "MapBackwash", 70, 1),
                  gen("21:05:00", "ExpeditionSubArea_Cavern", 70, 2)])
        self.assertEqual(tr.state["endgame"]["current"]["mechanics"], ["Expedition"])


class Poe2RaceTest(unittest.TestCase):
    def test_splits_and_lanes(self):
        t0 = time.time() - 10000
        st = lambda acts: {"game": "poe2", "character": "x", "act_reached": acts, "act_active": {},
                           "level_reached": {}, "clock": {"start": t0}, "zone": None, "endgame": {}}
        end = str(POE2.end)
        players = {
            # Through the Interludes (act 5), then maps: act 6 never entered.
            "A": {"state": st({"1": t0, "2": t0 + 100, "3": t0 + 200, "4": t0 + 300, "5": t0 + 400, end: t0 + 500})},
            "B": {"state": st({"1": t0, "2": t0 + 150, "3": t0 + 260})},
        }
        s = race_mod.summary(players, t0, None, None, None, game=POE2)
        a = s["acts"]["A"]
        self.assertEqual(sorted(int(k) for k in a), list(range(1, POE2.acts + 1)))
        self.assertEqual(a["5"]["t"], 500)                  # Interludes finished = reached the maps
        self.assertEqual(a[str(POE2.acts)]["t"], 500)       # last column = campaign time
        self.assertEqual(s["acts"]["B"]["2"]["gap"], 60)
        lanes = {l["name"]: l for l in s["lanes"]}
        self.assertTrue(lanes["A"]["done"])
        self.assertEqual(lanes["A"]["rank"], 1)
        self.assertLess(lanes["B"]["progress"], 3 / POE2.end)
        self.assertEqual(s["records"][0]["id"], "first_endgame")

    def test_moments_and_sounds_use_the_act_names(self):
        rules, s = RaceRules(), settings_mod.clean({"game": "poe2"})
        now = time.time()
        ev = {"kind": "act", "act": 6, "done": 5, "ts": now}
        new, _, moments = rules.process(ev, "Kolby", {"state": {}}, [], s, now=now, game=POE2)
        self.assertEqual(new["text"], "finished the Interludes first")
        self.assertEqual(moments[0]["title"], "FIRST TO FINISH THE INTERLUDES")
        ev = {"kind": "act", "act": POE2.end, "done": 5, "ts": now}
        new, _, moments = rules.process(ev, "Kolby", {"state": {}}, [], s, now=now, game=POE2)
        self.assertEqual(moments[0]["kind"], "campaign_done")
        self.assertEqual(sounds_mod.candidates(new, s, False, POE2.end), ["campaign_win", "campaign_done"])
        self.assertEqual(sounds_mod.candidates({"kind": "act", "act": 7}, s, False, 11), ["act_done"])
        self.assertEqual(s["game"], "poe2")
        self.assertEqual(settings_mod.clean({"game": "poe3"})["game"], "poe1")


class HubGameTest(unittest.IsolatedAsyncioTestCase):
    async def test_racers_and_profile(self):
        import tempfile
        import hub as hub_mod
        tmp = Path(tempfile.mkdtemp())
        h = hub_mod.Hub(0, tmp / "state.json", tmp / "sounds", tmp / "guides")
        h.players = {"A": {"name": "A", "state": {"game": "poe2", "act_reached": {}}},
                     "B": {"name": "B", "state": {"game": "poe1", "act_reached": {}}},
                     "C": {"name": "C", "state": None}}
        self.assertEqual(sorted(h.racers()), ["B", "C"])         # race game: PoE 1 by default
        h.settings["game"] = "poe2"
        self.assertEqual(sorted(h.racers()), ["A", "C"])
        full = h.full_payload()
        self.assertEqual(full["game"]["id"], "poe2")
        self.assertEqual(full["layout"][0]["zones"][0]["id"], "G1_town")
        self.assertEqual([g["id"] for g in full["games"]], ["poe1", "poe2"])


if __name__ == "__main__":
    unittest.main()
