"""Tests for per-player sounds: which one plays, checks, saving, and the hub sending them.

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

import settings as settings_mod  # noqa: E402
import sounds as snd  # noqa: E402

WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 200
BOSS, PLAIN = ["death_boss", "death"], ["death"]


def own(**events):
    return snd.clean_own({k: {"sound": f"builtin:{v}" if v else None} for k, v in events.items()})


class PickTest(unittest.TestCase):
    def setUp(self):
        self.s = settings_mod.clean(None)

    def src(self, keys, mine):
        got = snd.pick(keys, {"player": "Mira", "kind": "death"}, self.s, mine)
        return got and got["src"].split("/")[-1][:-4]

    def test_nothing_set_is_everyones(self):
        for mine in (None, {}):
            self.assertEqual((self.src(BOSS, mine), self.src(PLAIN, mine)), ("doom", "thud"))

    def test_own_sound_wins_even_over_a_more_specific_shared_one(self):
        mine = own(death="blip")
        self.assertEqual((self.src(BOSS, mine), self.src(PLAIN, mine)), ("blip", "blip"))
        mine = own(death="blip", death_boss="gong")
        self.assertEqual((self.src(BOSS, mine), self.src(PLAIN, mine)), ("gong", "blip"))

    def test_no_sound(self):
        mine = own(death=None)                       # everyone's boss death still plays
        self.assertEqual((self.src(BOSS, mine), self.src(PLAIN, mine)), ("doom", None))
        mine = own(death_boss=None)                  # doesn't fall back to the plain death
        self.assertEqual((self.src(BOSS, mine), self.src(PLAIN, mine)), (None, "thud"))
        mine = own(death_boss=None, death="blip")
        self.assertEqual((self.src(BOSS, mine), self.src(PLAIN, mine)), (None, "blip"))

    def test_an_event_that_is_off_for_everyone(self):
        self.assertIsNone(self.src(["level_any"], None))
        self.assertEqual(self.src(["level_any"], own(level_any="blip")), "blip")

    def test_voice_only_and_quiet(self):
        mine = snd.clean_own({"death": {"sound": None, "tts": True}})
        got = snd.pick(PLAIN, {"player": "Mira", "players": ["Mira"]}, self.s, mine)
        self.assertEqual((got["src"], got["say"]), (None, "Mira died"))
        self.s["sounds"]["quiet"] = True
        self.assertIsNone(snd.pick(PLAIN, {"player": "Mira"}, self.s, mine))

    def test_cooldown_is_per_player_for_own_sounds_only(self):
        ev = {"player": "Mira"}
        self.assertEqual(snd.pick(PLAIN, ev, self.s, own(death="blip"))["cool"], "death:Mira")
        self.assertEqual(snd.pick(PLAIN, ev, self.s, None)["cool"], "death")

    def test_values_are_checked(self):
        got = snd.clean_own({"death": {"sound": "gone.mp3", "vol": 50}, "act_together": {"sound": "builtin:blip"},
                             "race_start": {"sound": None}, "bogus": {}, "level_any": "x",
                             "boss_start": {"sound": "builtin:gong", "vol": 500, "tts": 1}}, {"builtin:gong"})
        self.assertEqual(got, {"boss_start": {"sound": "builtin:gong", "vol": 100, "tts": False}})
        self.assertEqual(snd.clean_own(None), {})


class HubPlayerSoundsTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp.test_utils import TestClient, TestServer
        import hub as hub_mod
        self.hub_mod = hub_mod
        self.tmp = Path(tempfile.mkdtemp())
        self.hub = self.new_hub()
        self.client = TestClient(TestServer(hub_mod.make_app(self.hub)))
        await self.client.start_server()
        self.agents = {}
        for name in ("Kolby", "Mira"):
            ws = self.agents[name] = await self.client.ws_connect("/ws/agent")
            await ws.send_json({"type": "hello", "player": name, "sent_at": time.time()})
        while len(self.hub.players) < 2:
            await asyncio.sleep(0.01)
        self.view = await self.client.ws_connect("/ws/view")
        await self.drain()

    def new_hub(self):
        return self.hub_mod.Hub(0, self.tmp / "state.json", self.tmp / "sounds")

    async def asyncTearDown(self):
        await self.client.close()

    async def drain(self):
        got = []
        while True:
            try:
                got.append(json.loads((await self.view.receive(timeout=0.2)).data))
            except asyncio.TimeoutError:
                return got

    async def set(self, name, events):
        return await self.client.post(f"/api/players/{name}/sounds", json={"events": events})

    async def sound_of(self, name, **ev):
        await self.agents[name].send_json({"type": "event", "sent_at": time.time(), "event": {"ts": time.time(), **ev}})
        for m in await self.drain():
            if m["type"] == "sound" or m.get("moment", {}).get("sound"):
                return m.get("sound") or m["moment"]["sound"]

    async def test_each_player_has_their_own(self):
        # Both saved at the same time: neither overwrites the other.
        await asyncio.gather(self.set("Mira", {"death": {"sound": "builtin:blip"}}),
                             self.set("Kolby", {"level_any": {"sound": "builtin:gong", "vol": 30}}))
        await self.drain()
        got = await self.sound_of("Mira", kind="death", zone="The Coast")
        self.assertEqual((got["src"], got["players"], got["cool"]), ("/static/sounds/blip.wav", ["Mira"], "death:Mira"))
        self.assertEqual((await self.sound_of("Kolby", kind="death", zone="The Coast"))["src"], "/static/sounds/thud.wav")
        got = await self.sound_of("Kolby", kind="level", level=12)
        self.assertEqual((got["src"], got["vol"]), ("/static/sounds/gong.wav", 0.3))
        self.assertIsNone(await self.sound_of("Mira", kind="level", level=12))
        # With a takeover, the player's own sound rides on it.
        got = await self.sound_of("Mira", kind="death", run="boss", boss="Sirus")
        self.assertEqual(got["src"], "/static/sounds/blip.wav")

    async def test_kept_after_a_restart_and_a_reset(self):
        await self.set("Mira", {"death": {"sound": "builtin:blip"}})
        await self.agents["Mira"].close()
        await self.client.post("/api/race", json={"action": "reset_all"})
        self.hub.save()
        self.assertEqual(self.new_hub().player_sounds, self.hub.player_sounds)
        self.assertEqual(self.hub.player_sounds["Mira"]["death"]["sound"], "builtin:blip")

    async def test_a_deleted_sound_is_everyones_again(self):
        sid = self.hub.library.add(WAV, "horn.wav")
        await self.set("Mira", {"death": {"sound": sid}, "boss_start": {"sound": None}})
        await self.drain()
        await self.client.delete(f"/api/sounds/{sid}")
        self.assertEqual(list(self.hub.player_sounds["Mira"]), ["boss_start"])
        self.assertIn({"type": "player_sounds", "player": "Mira", "events": self.hub.player_sounds["Mira"]}, await self.drain())
        self.assertEqual((await self.sound_of("Mira", kind="death", zone="The Coast"))["src"], "/static/sounds/thud.wav")

    async def test_bad_requests_and_clearing(self):
        self.assertEqual((await self.set("Nobody", {})).status, 404)
        self.assertEqual((await self.client.post("/api/players/Mira/sounds", json=[1])).status, 400)
        await self.set("Mira", {"death": {"sound": "builtin:blip"}})
        await self.set("Mira", {})
        self.assertEqual(self.hub.player_sounds, {})

    async def test_race_start_is_about_everyone(self):
        await self.client.post("/api/race", json={"action": "start"})
        self.assertEqual([m["sound"]["players"] for m in await self.drain() if m["type"] == "sound"], [[]])


if __name__ == "__main__":
    unittest.main()
