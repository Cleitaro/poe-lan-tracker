"""Per-player race clock: the agent's personal clock, per-player splits and gaps,
and "fastest to Act N" takeovers.

    python -m unittest discover -s tests -v
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import race as race_mod  # noqa: E402
import settings as settings_mod  # noqa: E402
from logparse import Tracker  # noqa: E402
from moments import RaceRules  # noqa: E402


def L(t, msg, lv="INFO", day="2026/11/07"):
    return f"{day} {t} 1 cffb0734 [{lv} Client 42] {msg}"


def gen(t, area, level=1, seed=5, day="2026/11/07"):
    return L(t, f'Generating level {level} area "{area}" with seed {seed}', "DEBUG", day)


def feed(tr, lines):
    evs = []
    for x in lines:
        evs += tr.feed(x)
    return evs


class AgentClockTest(unittest.TestCase):
    def test_starts_at_twilight_strand(self):
        t = Tracker("Bob")
        feed(t, [gen("19:00:00", "1_1_town", 13), L("19:30:00", ": Bob (Witch) is now level 30")])
        self.assertIsNone(t.state["clock"]["start"])          # no strand entry: unknown
        feed(t, [gen("20:00:00", "1_1_1")])
        self.assertIsNotNone(t.state["clock"]["start"])

    def test_away_rules(self):
        t = Tracker("Bob")
        evs = feed(t, [
            gen("20:00:00", "1_1_1"),
            L("20:05:00", ": Bob (Witch) is now level 2"),          # +5 min
            gen("20:30:00", "1_1_2", 2, 6),                          # 25 min silence: capped at 20
            L("20:31:00", ': AFK mode is now ON. Autoreply "x"'),     # +1 min
            L("20:41:00", ": AFK mode is now OFF."),                 # AFK: +0
            "2026/11/07 22:00:00 ***** LOG FILE OPENING *****",      # game closed: +0
            gen("22:00:10", "1_2_town", 13, 1),                      # +10 s
        ])
        self.assertAlmostEqual(t.state["clock"]["active"], (5 + 20 + 1) * 60 + 10)
        act2 = next(e for e in evs if e["kind"] == "act" and e["act"] == 2)
        self.assertEqual(act2["t_active"], 26 * 60 + 10)
        self.assertEqual(act2["t_wall"], 2 * 3600 + 10)
        self.assertEqual(t.state["level_active"]["2"], 300)

    def test_cap_from_hub(self):
        t = Tracker("Bob")
        t.set_cap(5 * 60)
        feed(t, [gen("20:00:00", "1_1_1"), gen("20:30:00", "1_1_2", 2, 6)])
        self.assertEqual(t.state["clock"]["active"], 300)

    def test_new_character_restarts_the_clock(self):
        t = Tracker()
        feed(t, [gen("20:00:00", "1_1_1"), gen("21:00:00", "1_2_town", 13, 1),
                 gen("23:00:00", "1_1_1", 1, 9)])
        self.assertEqual(t.state["clock"]["active"], 0)
        self.assertEqual(t.state["act_active"], {"1": 0})


def player(name, start, acts_wall, acts_active, **extra):
    st = {"character": name, "deaths": 0, "level": 50, "zone": None,
          "act_reached": {str(a): start + w for a, w in acts_wall.items()},
          "act_active": {str(a): v for a, v in acts_active.items()},
          "level_reached": {}, "level_active": {},
          "clock": {"start": start, "active": 0, "last_ts": start, "afk": False, "cap": 1200},
          "endgame": {"runs_total": 0, "map_time": 0}}
    st.update(extra)
    return {"name": name, "state": st}


class PersonalSummaryTest(unittest.TestCase):
    counts = {a: 10 for a in range(1, 11)}

    def setUp(self):
        T = 1_800_000_000
        # Early started first but is slower; Late joined 5 h later and is faster.
        self.players = {
            "Early": player("Early", T, {1: 0, 2: 3600}, {1: 0, 2: 3000}),
            "Late": player("Late", T + 5 * 3600, {1: 0, 2: 2400}, {1: 0, 2: 2100}),
        }
        self.start = T

    def test_shared_clock_favours_who_got_there_first(self):
        s = race_mod.summary(self.players, self.start, self.counts, clock={"mode": "shared"})
        # split "1" = Act 1 finished = entering Act 2
        self.assertEqual(s["acts"]["Early"]["1"]["gap"], 0)
        self.assertEqual(s["acts"]["Late"]["1"]["gap"], 5 * 3600 + 2400 - 3600)
        self.assertNotIn("2", s["acts"]["Early"])            # Act 2 not finished yet

    def test_personal_clock_compares_own_times(self):
        s = race_mod.summary(self.players, self.start, self.counts,
                             clock={"mode": "personal", "pause_away": True})
        self.assertEqual(s["acts"]["Late"]["1"], {"t": 2100, "gap": 0})
        self.assertEqual(s["acts"]["Early"]["1"], {"t": 3000, "gap": 900})
        self.assertEqual(s["lanes"][0]["name"], "Late")         # same act: quicker own time first
        wall = race_mod.summary(self.players, self.start, self.counts,
                                clock={"mode": "personal", "pause_away": False})
        self.assertEqual(wall["acts"]["Late"]["1"], {"t": 2400, "gap": 0})
        self.assertEqual(wall["clock"]["mode"], "personal")

    def test_unknown_start_is_left_out(self):
        self.players["Early"]["state"]["clock"]["start"] = None
        self.players["Early"]["state"]["act_active"] = {}
        s = race_mod.summary(self.players, self.start, self.counts, clock={"mode": "personal", "pause_away": True})
        self.assertNotIn("1", s["acts"]["Early"])


class FastestMomentTest(unittest.TestCase):
    def setUp(self):
        self.rules = RaceRules()
        self.settings = settings_mod.clean({"clock": {"mode": "personal"}})

    def act(self, name, own, best, act=3, others=()):
        ev = {"kind": "act", "act": act, "ts": 1_800_000_000.0}
        return self.rules.process(ev, name, {"state": {}}, [], self.settings, now=1_800_000_000.0,
                                  personal={"own": own, "best": best, "others": list(others)})

    def test_first_time_then_new_fastest_then_slower(self):
        new, _, ms = self.act("Early", 3000, None)
        self.assertTrue(new["fastest"] and new["highlight"])
        self.assertEqual(ms[0]["title"], "FASTEST TO FINISH ACT 2")
        new, _, ms = self.act("Late", 2100, ("Early", 3000))
        self.assertEqual(ms[0]["title"], "NEW FASTEST TO FINISH ACT 2")
        self.assertEqual((ms[0]["prev"], ms[0]["prev_t"], ms[0]["t"]), ("Early", 3000, 2100))
        new, _, ms = self.act("Slow", 4000, ("Late", 2100))
        self.assertFalse(new["highlight"])
        self.assertEqual(ms, [])

    def test_campaign_place_by_own_time(self):
        new, _, ms = self.act("Late", 20000, ("Early", 30000), act=11, others=[30000])
        self.assertEqual(new["place"], 1)
        self.assertEqual(ms[0]["t"], 20000)

    def test_settings(self):
        c = settings_mod.clean({"clock": {"mode": "nope", "silence_min": 999}})["clock"]
        self.assertEqual(c, {"mode": "shared", "pause_away": True, "silence_min": 240})


if __name__ == "__main__":
    unittest.main()


class AgentReplayTest(unittest.TestCase):
    def test_replay_starts_at_the_characters_strand_entry(self):
        import tempfile
        import agent as agent_mod
        path = Path(tempfile.mkdtemp()) / "Client.txt"
        old = [gen("10:00:00", "1_1_1", day="2026/11/05"), L("10:05:00", ": Old (Witch) is now level 2", day="2026/11/05")]
        filler = [L("11:00:00", "Connecting to instance server at 1.2.3.4:6112", day="2026/11/05")] * 60000   # ~5 MB
        new = [gen("20:00:00", "1_1_1", day="2026/11/06"), L("20:03:00", ": Kolby (Witch) is now level 2", day="2026/11/06"),
               gen("21:00:00", "1_2_town", 13, 1, day="2026/11/07")]   # two days later
        path.write_text("\n".join(old + filler + new) + "\n", encoding="utf-8")
        a = agent_mod.Agent({"log": str(path), "player": "Kolby"})
        a.replay(str(path))
        st = a.tracker.state
        self.assertEqual(st["character"], "Kolby")
        self.assertEqual(st["act_reached"]["2"] - st["clock"]["start"], 25 * 3600)
        self.assertIn("2", st["act_active"])
