"""Tests for the hub logic added in step 2: settings, moments, race summary, and the hub
wiring them together over real WebSockets.

    python -m unittest discover -s tests -v
"""
import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import race as race_mod  # noqa: E402
import settings as settings_mod  # noqa: E402
from moments import RaceRules  # noqa: E402

NOW = 1_800_000_000.0


def player(name, together=(), **state):
    st = {"character": name, "class": "Witch", "level": 10, "deaths": 0, "act_reached": {},
          "level_reached": {}, "zone": None, "endgame": {"runs_total": 0, "map_time": 0}}
    st.update(state)
    return {"name": name, "together": list(together), "state": st}


class SettingsTest(unittest.TestCase):
    def test_defaults_when_empty_or_garbage(self):
        self.assertEqual(settings_mod.clean(None), settings_mod.DEFAULTS)
        self.assertEqual(settings_mod.clean("nope"), settings_mod.DEFAULTS)

    def test_values_are_clamped_and_parsed(self):
        s = settings_mod.clean({
            "tv": {"scenes": [{"id": "night", "on": False, "sec": 2}, {"id": "bogus"},
                              {"id": "race", "sec": "45"}], "skip_empty": "yes"},
            "takeover": {"sec": 999, "map_death_tier": 0, "levels": "90; 95, abc, 100, 95"},
            "ticker": {"count": 9},
        })
        self.assertEqual([x["id"] for x in s["tv"]["scenes"]], ["night", "race", "map", "endgame"])
        self.assertEqual(s["tv"]["scenes"][0], {"id": "night", "on": False, "sec": 5})
        self.assertEqual(s["tv"]["scenes"][1]["sec"], 45)
        self.assertTrue(s["tv"]["skip_empty"])          # not a bool -> default
        self.assertEqual(s["takeover"]["sec"], 60)
        self.assertEqual(s["takeover"]["map_death_tier"], 1)
        self.assertEqual(s["takeover"]["levels"], [90, 95, 100])
        self.assertEqual(s["ticker"]["count"], 5)


class MomentsTest(unittest.TestCase):
    def setUp(self):
        self.rules = RaceRules()
        self.settings = settings_mod.clean(None)
        self.events = []

    def send(self, name, ev, rec=None, now=NOW, settings=None):
        ev = {"ts": now, **ev}
        new, replaced, moments = self.rules.process(ev, name, rec or player(name), self.events,
                                                    settings or self.settings, now=now)
        if new:
            self.events.append(new)
        return new, replaced, moments

    def test_first_to_act_then_not_first(self):
        new, _, ms = self.send("Kolby", {"kind": "act", "act": 3, "text": "reached Act 3"})
        self.assertTrue(new["first"] and new["highlight"])
        self.assertEqual(ms[0]["kind"], "act_first")
        self.assertEqual(ms[0]["title"], "FIRST TO FINISH ACT 2")   # entering Act 3 = Act 2 done
        new, _, ms = self.send("Oren", {"kind": "act", "act": 3, "text": "reached Act 3"}, now=NOW + 600)
        self.assertFalse(new["highlight"])
        self.assertEqual(ms, [])

    def test_partied_players_merge_into_one_event_and_moment(self):
        _, _, ms1 = self.send("Kolby", {"kind": "act", "act": 7, "text": "reached Act 7"},
                              rec=player("Kolby", ["Mira"]))
        new, replaced, ms2 = self.send("Mira", {"kind": "act", "act": 7, "text": "reached Act 7"},
                                       rec=player("Mira", ["Kolby"]), now=NOW + 20)
        self.assertIsNone(new)
        self.assertEqual(replaced["players"], ["Kolby", "Mira"])
        self.assertEqual(replaced["text"], "finished Act 6 together")
        self.assertEqual(len(self.events), 1)
        self.assertEqual(ms2[0]["id"], ms1[0]["id"])        # same takeover, updated
        self.assertEqual(ms2[0]["players"], ["Kolby", "Mira"])

    def test_no_merge_when_not_partied_or_too_late(self):
        self.send("Kolby", {"kind": "act", "act": 7}, rec=player("Kolby", ["Mira"]))
        new, replaced, _ = self.send("Oren", {"kind": "act", "act": 7}, now=NOW + 10)
        self.assertIsNotNone(new)
        new, replaced, _ = self.send("Mira", {"kind": "act", "act": 7},
                                     rec=player("Mira", ["Kolby"]), now=NOW + 400)
        self.assertIsNotNone(new)
        self.assertIsNone(replaced)

    def test_merge_uses_recent_partners_when_no_longer_together(self):
        self.send("Kolby", {"kind": "act", "act": 3}, rec=player("Kolby"))
        new, replaced, _ = self.rules.process({"kind": "act", "act": 3, "ts": NOW + 15}, "Mira",
                                              player("Mira"), self.events, self.settings,
                                              now=NOW + 15, partners={"Kolby"})
        self.assertIsNone(new)
        self.assertEqual(replaced["players"], ["Kolby", "Mira"])

    def test_not_first_when_someone_already_reached_the_act(self):
        new, _, ms = self.rules.process({"kind": "act", "act": 2, "ts": NOW}, "Oren", player("Oren"),
                                        self.events, self.settings, now=NOW,
                                        reached_before={"2": "Kolby"})
        self.assertFalse(new["highlight"])
        self.assertEqual(ms, [])
        self.assertEqual(self.rules.firsts["2"]["players"], ["Kolby"])

    def test_campaign_finish_order(self):
        _, _, ms = self.send("Thorne", {"kind": "act", "act": 11})
        self.assertEqual((ms[0]["kind"], ms[0]["place"]), ("campaign_done", 1))
        new, _, ms = self.send("Sable", {"kind": "act", "act": 11}, now=NOW + 1000)
        self.assertEqual(new["place"], 2)
        self.assertEqual(ms[0]["place"], 2)

    def test_level_milestones(self):
        _, _, ms = self.send("Thorne", {"kind": "level", "level": 89})
        self.assertEqual(ms, [])
        new, _, ms = self.send("Thorne", {"kind": "level", "level": 90})
        self.assertTrue(new["highlight"])
        self.assertEqual(ms[0]["title"], "LEVEL 90")

    def test_deaths(self):
        _, _, ms = self.send("Sable", {"kind": "death", "run": "boss", "boss": "Sirus", "run_deaths": 2})
        self.assertEqual((ms[0]["kind"], ms[0]["target"], ms[0]["run_deaths"]), ("boss_death", "Sirus", 2))
        _, _, ms = self.send("Sable", {"kind": "death", "run": "map", "tier": 14, "zone": "Strand"})
        self.assertEqual(ms[0]["title"], "DEATH IN A T14 MAP")
        new, _, ms = self.send("Sable", {"kind": "death", "run": "map", "tier": 10})
        self.assertTrue(new["highlight"])                # still a highlight in the feed
        self.assertEqual(ms, [])                         # but below the takeover tier
        _, _, ms = self.send("Oren", {"kind": "death", "run": None, "zone": "The Ledge"})
        self.assertEqual(ms, [])                         # every_death off by default
        s = settings_mod.clean({"takeover": {"every_death": True}})
        _, _, ms = self.send("Oren", {"kind": "death", "run": None, "zone": "The Ledge"}, settings=s)
        self.assertEqual(ms[0]["kind"], "death")

    def test_boss_start_and_switches(self):
        _, _, ms = self.send("Sable", {"kind": "boss", "boss": "Sirus", "attempt": 5})
        self.assertEqual((ms[0]["kind"], ms[0]["attempt"]), ("boss_start", 5))
        off = settings_mod.clean({"takeover": {"boss_start": False}})
        new, _, ms = self.send("Sable", {"kind": "boss", "boss": "Sirus"}, settings=off)
        self.assertTrue(new["highlight"])
        self.assertEqual(ms, [])

    def test_late_events_get_no_takeover(self):
        new, _, ms = self.send("Sable", {"kind": "boss", "boss": "Sirus", "ts": NOW - 600})
        self.assertTrue(new["highlight"])
        self.assertEqual(ms, [])

    def test_quiet_events_and_ids(self):
        a, _, _ = self.send("Thorne", {"kind": "map", "tier": 14})
        b, _, _ = self.send("Thorne", {"kind": "zone"})
        self.assertFalse(a["highlight"] or b["highlight"])
        self.assertEqual(b["id"], a["id"] + 1)

    def test_map_banners(self):
        new, _, ms = self.send("Kolby", {"kind": "death", "zone": "The Red Vale", "act": 1})
        self.assertTrue(new["notice"])                  # no takeover for it, a banner all the same
        self.assertEqual(ms, [])
        self.assertTrue(self.send("Kolby", {"kind": "boss", "boss": "Sirus"})[0]["notice"])
        self.assertTrue(self.send("Kolby", {"kind": "level", "level": 90})[0]["notice"])
        self.assertTrue(self.send("Kolby", {"kind": "act", "act": 2})[0]["notice"])
        self.assertTrue(self.send("Oren", {"kind": "act", "act": 2})[0]["notice"])         # not only the first
        for ev in ({"kind": "act", "act": 1}, {"kind": "level", "level": 42}, {"kind": "zone", "zone": "x"},
                   {"kind": "map", "tier": 16}):
            self.assertNotIn("notice", self.send("Sable", ev)[0], ev)
        late = self.send("Kolby", {"kind": "death", "ts": NOW - 600})[0]
        self.assertNotIn("notice", late)
        off = settings_mod.clean({"map": {"notices": False}})
        self.assertNotIn("notice", self.send("Kolby", {"kind": "death"}, settings=off)[0])

    def test_a_beaten_record_says_whose_it_was(self):
        personal = {"own": 100, "best": ("Oren", 160), "others": [160]}
        new, _, _ = self.rules.process({"kind": "act", "act": 3, "ts": NOW}, "Kolby", player("Kolby"), [],
                                       self.settings, now=NOW, personal=personal)
        self.assertEqual((new["record"], new["t"], new["prev"], new["prev_t"]), (True, 100, "Oren", 160))

    def test_old_settings_get_the_map_scene_last(self):
        old = {"tv": {"scenes": [{"id": i, "on": True, "sec": 30} for i in ("race", "endgame", "night")]}}
        self.assertEqual([x["id"] for x in settings_mod.clean(old)["tv"]["scenes"]], ["race", "endgame", "night", "map"])

    def test_persistence_round_trip(self):
        self.send("Kolby", {"kind": "act", "act": 2})
        again = RaceRules(json.loads(json.dumps(self.rules.to_json())))
        new, _, ms = again.process({"kind": "act", "act": 2, "ts": NOW}, "Oren", player("Oren"), [],
                                   self.settings, now=NOW)
        self.assertFalse(new["highlight"])
        self.assertEqual(ms, [])


class RaceSummaryTest(unittest.TestCase):
    counts = {a: 10 for a in range(1, 11)}

    def setUp(self):
        self.start = NOW
        t = lambda m: NOW + m * 60  # noqa: E731
        self.players = {
            "Thorne": player("Thorne", act_reached={str(a): t(a * 40) for a in range(1, 12)}, deaths=4,
                             endgame={"runs_total": 41, "map_time": 41 * 245}),
            "Sable": player("Sable", act_reached={str(a): t(a * 42) for a in range(1, 12)}, deaths=7,
                            endgame={"runs_total": 33, "map_time": 33 * 288}),
            "Kolby": player("Kolby", act_reached={str(a): t(a * 45) for a in range(1, 8)}, deaths=2,
                            zone={"act": 7, "index": 6, "kind": "campaign"}),
            "Oren": player("Oren", act_reached={str(a): t(a * 50) for a in range(1, 6)}, deaths=0,
                           zone={"act": 5, "index": 2, "kind": "campaign"}),
        }
        for rec in self.players.values():
            race_mod.update_furthest(rec)

    def test_lanes_rank_and_pace(self):
        s = race_mod.summary(self.players, self.start, self.counts)
        self.assertEqual([l["name"] for l in s["lanes"]], ["Thorne", "Sable", "Kolby", "Oren"])
        lanes = {l["name"]: l for l in s["lanes"]}
        self.assertAlmostEqual(lanes["Thorne"]["progress"], 10.5 / 11, places=3)
        self.assertAlmostEqual(lanes["Kolby"]["progress"], (6 + 0.65) / 11, places=3)
        self.assertEqual(lanes["Thorne"]["pace"], {"campaign": 440 * 60, "gap": 0})
        self.assertEqual(lanes["Sable"]["pace"]["gap"], 22 * 60)
        self.assertEqual(lanes["Kolby"]["pace"], {"act": 6, "gap": (45 - 40) * 7 * 60})   # in Act 7: Act 6 done

    def test_splits_and_records(self):
        s = race_mod.summary(self.players, self.start, self.counts)
        # split "3" = Act 3 finished = Act 4 entered
        self.assertEqual(s["acts"]["Thorne"]["3"], {"t": 160 * 60, "gap": 0})
        self.assertEqual(s["acts"]["Oren"]["3"]["gap"], 40 * 60)
        self.assertNotIn("5", s["acts"]["Oren"])                # in Act 5: not finished
        self.assertEqual(s["acts"]["Thorne"]["10"]["t"], 440 * 60)   # campaign time
        self.assertNotIn("11", s["acts"]["Thorne"])
        rec = {r["id"]: r for r in s["records"]}
        self.assertEqual(rec["first_endgame"]["players"], ["Thorne"])
        self.assertEqual(rec["most_maps"]["value"], 41)
        self.assertEqual(rec["fewest_deaths"]["players"], ["Oren"])
        self.assertEqual(rec["most_deaths"]["players"], ["Sable"])
        self.assertEqual(rec["fastest_maps"]["value"], 245)

    def test_furthest_does_not_go_back_to_town(self):
        kolby = self.players["Kolby"]
        kolby["state"]["zone"] = {"act": 7, "index": 0, "kind": "town"}
        race_mod.update_furthest(kolby)
        self.assertEqual(kolby["furthest"], {"act": 7, "index": 6})

    def test_splits_before_reset_are_ignored(self):
        s = race_mod.summary(self.players, None, self.counts, since=NOW + 10_000 * 60)
        self.assertEqual(s["acts"]["Thorne"], {})
        self.assertTrue(all(l["progress"] < 1 for l in s["lanes"]))


class HubIntegrationTest(unittest.IsolatedAsyncioTestCase):
    """Agent and dashboard over real WebSockets: an act-first and a boss fight reach the screen."""

    async def asyncSetUp(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        import hub as hub_mod
        self.tmp = Path(tempfile.mkdtemp()) / "state.json"
        self.hub = hub_mod.Hub(0, self.tmp)
        app = web.Application()
        app.add_routes([web.get("/ws/agent", self.hub.ws_agent), web.get("/ws/view", self.hub.ws_view),
                        web.post("/api/settings", self.hub.api_settings_post),
                        web.post("/api/race", self.hub.api_race)])
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def collect(self, view, until_type, quiet=0.3, timeout=3.0):
        """Read messages until `until_type` was seen and nothing more arrives for `quiet` s."""
        got, seen = [], False
        end = time.time() + timeout
        while time.time() < end:
            try:
                msg = json.loads((await view.receive(timeout=quiet if seen else end - time.time())).data)
            except asyncio.TimeoutError:
                break
            got.append(msg)
            seen = seen or msg["type"] == until_type
        return got

    async def test_moments_reach_the_dashboard(self):
        view = await self.client.ws_connect("/ws/view")
        full = json.loads((await view.receive()).data)
        self.assertEqual(full["settings"], settings_mod.DEFAULTS)
        agent = await self.client.ws_connect("/ws/agent")
        now = time.time()
        await agent.send_json({"type": "hello", "player": "Kolby", "sent_at": now})
        state = player("Kolby", act_reached={"1": now - 30, "2": now},
                       zone={"act": 2, "index": 1, "kind": "campaign", "name": "The Old Fields"})["state"]
        await agent.send_json({"type": "event", "sent_at": now,
                               "event": {"kind": "act", "act": 2, "ts": now, "text": "reached Act 2"}})
        await agent.send_json({"type": "state", "state": state, "sent_at": now})
        msgs = await self.collect(view, "summary")
        kinds = [m["type"] for m in msgs]
        self.assertIn("moment", kinds)
        moment = next(m["moment"] for m in msgs if m["type"] == "moment")
        summary = [m["summary"] for m in msgs if m["type"] == "summary"][-1]
        self.assertEqual((moment["title"], moment["players"], moment["sec"]), ("FIRST TO FINISH ACT 1", ["Kolby"], 10))
        event = next(m["event"] for m in msgs if m["type"] == "event")
        self.assertTrue(event["highlight"] and event["first"])
        self.assertEqual(event["sigil"], "circle")
        self.assertEqual(summary["lanes"][0]["name"], "Kolby")

        # Settings change: pushed to the screen and applied to the next moment.
        resp = await self.client.post("/api/settings", json={"takeover": {"sec": 6}})
        self.assertEqual((await resp.json())["takeover"]["sec"], 6)
        pushed = await self.collect(view, "settings")
        self.assertEqual(pushed[-1]["settings"]["takeover"]["sec"], 6)
        await agent.send_json({"type": "event", "sent_at": time.time(),
                               "event": {"kind": "boss", "boss": "Sirus", "attempt": 1, "ts": time.time()}})
        msgs = await self.collect(view, "moment")
        moment = next(m["moment"] for m in msgs if m["type"] == "moment")
        self.assertEqual((moment["kind"], moment["sec"]), ("boss_start", 6))

        # Reset: firsts start over, history cleared.
        await self.client.post("/api/race", json={"action": "reset_all"})
        msgs = await self.collect(view, "full")
        self.assertEqual([m for m in msgs if m["type"] == "full"][-1]["events"], [])
        self.assertEqual(self.hub.rules.firsts, {})
        await agent.close()
        await view.close()


if __name__ == "__main__":
    unittest.main()
