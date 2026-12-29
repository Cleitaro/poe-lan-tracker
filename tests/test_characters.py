"""Tests for whose character is whose: partied players see each other's level-ups, and the
two PCs report them a moment apart.

    python -m unittest discover -s tests -v
"""
import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import hub as hub_mod  # noqa: E402
from logparse import Tracker  # noqa: E402


class Net:
    """The real hub and trackers for a few players, on a simulated clock."""

    def __init__(self, *names):
        self.now, self.wake, self.sent, self.changes = 0.0, None, [], []
        self.told = []                       # every (PC, names to ignore) the hub sent
        self.hub = hub_mod.Hub(0, Path(tempfile.gettempdir()) / "no-such-state.json")
        self.hub.clock = lambda: self.now
        self.hub._decide_in = lambda s: setattr(self, "wake", None if s is None else self.now + s)
        self.trackers = {n: Tracker() for n in names}
        for i, n in enumerate(names):
            self.hub.players[n] = {"name": n, "state": None, "online": True, **hub_mod.identity(i)}
            self.hub.agent_ws[n] = self.agent(n)

    def agent(net, name):
        class Agent:
            async def send_json(self, msg):
                net.sent.append((name, msg["names"]))
                net.told.append((name, msg["names"]))
        return Agent()

    async def report(self, *names):
        """These PCs send their state, one after the other; the hub's answers are applied."""
        names = list(names)
        while names:
            n = names.pop(0)
            self.hub.players[n]["state"] = copy.deepcopy(self.trackers[n].state)
            await self.decide()
            while self.sent:
                other, excluded = self.sent.pop(0)
                self.trackers[other].set_excluded(excluded)
                names.append(other)
        self.changes.append(self.following())

    async def decide(self):
        await self.hub.resolve_characters()

    async def wait(self, seconds):
        end = self.now + seconds
        while self.wake is not None and self.wake <= end:
            self.now, self.wake = max(self.now, self.wake), None
            await self.decide()
            await self.report(*dict.fromkeys(n for n, _ in self.apply()))
        self.now = end

    def apply(self):
        got, self.sent = self.sent, []
        for n, excluded in got:
            self.trackers[n].set_excluded(excluded)
        return got

    def level(self, char, lvl, *logs):
        for n in logs:
            self.trackers[n]._on_level(self.now, char, "Witch", lvl)

    def following(self):
        return {n: t.following for n, t in self.trackers.items()}

    def conflicts(self):
        return {n: p["conflict"] for n, p in self.hub.players.items() if p.get("conflict")}


OWN = {"Kolby": "K", "Mira": "M"}


class CharacterTest(unittest.IsolatedAsyncioTestCase):
    async def test_the_first_pc_to_report_doesnt_win_the_name(self):
        net = Net("Kolby", "Mira")
        net.level("K", 2, "Kolby")
        net.level("M", 2, "Mira")
        await net.report("Kolby", "Mira")
        await net.wait(5)
        self.assertEqual(net.following(), OWN)
        net.changes.clear()
        for lvl in range(3, 60):                      # every line in both logs, Mira's PC faster
            for char in "KM":
                net.level(char, lvl, "Kolby", "Mira")
                await net.report("Mira")
                await net.wait(0.3)
                await net.report("Kolby")
                await net.wait(60)
        self.assertTrue(all(c == OWN for c in net.changes), "a card changed character")
        self.assertEqual(net.conflicts(), {})

    async def test_a_late_report_doesnt_lose_the_name(self):
        net = Net("Kolby", "Mira")
        net.level("K", 2, "Kolby", "Mira")
        await net.report("Mira")                      # Kolby's PC hasn't reported yet
        await net.wait(0.3)
        await net.report("Kolby")
        await net.wait(3)
        self.assertNotIn(("Kolby", ["K"]), net.told)

    async def test_recent_counts_a_little_apart_the_total_decides(self):
        # Two level-ups logged in another order: the last 20 lines don't end the same way.
        net = Net("Kolby", "Mira")
        for n, recent, total in (("Kolby", 10, 30), ("Mira", 11, 29)):
            net.hub.players[n]["state"] = {"character": "K", "seen": [{"name": "K", "recent": recent, "total": total}]}
        await net.decide()
        net.now += 3
        await net.decide()
        self.assertEqual(net.hub.names["K"]["owner"], "Kolby")
        # Clearly more recent ones still win over an old total (the character moved to another PC).
        net.hub.players["Mira"]["state"]["seen"][0].update(recent=18)
        await net.decide()
        net.now += 3
        await net.decide()
        self.assertEqual(net.hub.names["K"]["owner"], "Mira")

    async def test_same_level_ups_from_the_start_asks_for_a_pick(self):
        net = Net("Kolby", "Mira")
        for lvl in (2, 3):
            net.level("K", lvl, "Kolby", "Mira")
            net.level("M", lvl, "Kolby", "Mira")
        await net.report("Kolby", "Mira")
        self.assertEqual(net.conflicts(), {})         # not decided yet: no warning
        await net.wait(3)
        self.assertEqual(set(net.conflicts()), {"Kolby", "Mira"})
        # One player picks: that settles both, at once.
        net.trackers["Kolby"].set_manual("K")
        await net.report("Kolby")
        self.assertEqual(net.following(), OWN)
        self.assertEqual(net.conflicts(), {})

    async def test_one_clear_owner_settles_the_other_name(self):
        net = Net("Kolby", "Mira")
        net.level("K", 2, "Kolby")                    # only Kolby had a level-up alone
        for lvl in (3, 4):
            net.level("K", lvl, "Kolby", "Mira")
            net.level("M", lvl, "Kolby", "Mira")
        await net.report("Mira", "Kolby")
        await net.wait(3)
        self.assertEqual(net.following(), OWN)
        self.assertEqual(net.conflicts(), {})

    async def test_seen_dying_only_is_not_a_claim(self):
        net = Net("Kolby", "Mira")
        net.trackers["Mira"]._char("K", 0)["deaths"] = 1
        net.trackers["Mira"]._sync()
        await net.report("Mira")
        await net.wait(3)
        self.assertNotIn("K", net.hub.names)

    async def test_a_player_who_leaves_frees_the_name(self):
        net = Net("Kolby", "Mira")
        net.level("K", 2, "Kolby", "Mira")
        net.level("K", 3, "Kolby")
        await net.report("Kolby", "Mira")
        await net.wait(3)
        self.assertEqual(net.hub.names["K"]["owner"], "Kolby")
        net.hub.players["Kolby"]["online"] = False
        await net.decide()
        await net.wait(3)
        self.assertEqual(net.hub.names["K"]["owner"], "Mira")

    async def test_the_hub_decides_by_itself_after_the_wait(self):
        """With the real clock and timer: nobody reports again, the decision still comes."""
        import asyncio
        old, hub_mod.SETTLE = hub_mod.SETTLE, 0.05
        try:
            net = Net("Kolby", "Mira")
            del net.hub._decide_in
            net.hub.clock = __import__("time").monotonic
            net.level("K", 2, "Kolby", "Mira")
            net.level("K", 3, "Kolby")
            for n in net.trackers:
                net.hub.players[n]["state"] = copy.deepcopy(net.trackers[n].state)
            await net.hub.push_players(["Kolby", "Mira"])
            self.assertNotIn(("Mira", ["K"]), net.sent)
            await asyncio.sleep(0.2)
            self.assertIn(("Mira", ["K"]), net.sent)
        finally:
            hub_mod.SETTLE = old


if __name__ == "__main__":
    unittest.main()
