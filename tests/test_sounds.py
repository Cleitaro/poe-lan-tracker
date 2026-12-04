"""Tests for TV sounds: settings, which event plays which sound, the library, and the hub
sending sounds (with a takeover, or on their own) only for live events.

    python -m unittest discover -s tests -v
"""
import asyncio
import io
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import settings as settings_mod  # noqa: E402
import sounds as snd  # noqa: E402
from moments import RaceRules  # noqa: E402

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 200
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 200


def cfg(**sounds):
    s = settings_mod.clean(None)
    s["sounds"] = snd.clean({**s["sounds"], **sounds})
    return s


class SoundSettingsTest(unittest.TestCase):
    def test_defaults(self):
        s = settings_mod.clean(None)
        self.assertEqual(s["sounds"], snd.DEFAULTS)
        self.assertEqual(s["sounds"]["events"]["act_first"]["sound"], "builtin:chime")
        self.assertIsNone(s["sounds"]["events"]["act_done"]["sound"])       # off by default
        self.assertEqual(set(s["sounds"]["events"]), set(snd.KEYS))

    def test_values_are_checked(self):
        s = snd.clean({"cooldown": 999, "map_tier": "x", "quiet": "yes", "events": {
            "death": {"sound": "builtin:nope", "vol": 150, "tts": 1},
            "boss_start": {"sound": "abc123.mp3", "vol": "40", "tts": True},
            "level_any": {"sound": None},
            "bogus": {"sound": "builtin:chime"},
        }}, known={"builtin:chime"})
        self.assertEqual((s["cooldown"], s["map_tier"], s["quiet"]), (60, 16, False))
        self.assertEqual(s["events"]["death"], {"sound": None, "vol": 100, "tts": False})
        self.assertEqual(s["events"]["boss_start"], {"sound": None, "vol": 40, "tts": True})  # not in library
        self.assertNotIn("bogus", s["events"])
        # Without a library to check against, an uploaded id is kept.
        self.assertEqual(snd.clean({"events": {"death": {"sound": "abc.mp3"}}})["events"]["death"]["sound"], "abc.mp3")


class CandidatesTest(unittest.TestCase):
    def setUp(self):
        self.s = cfg()

    def c(self, merged=False, **ev):
        return snd.candidates(ev, self.s, merged)

    def test_acts(self):
        self.assertEqual(self.c(kind="act", act=1), [])                               # Strand: nothing
        self.assertEqual(self.c(kind="act", act=4), ["act_done"])
        self.assertEqual(self.c(kind="act", act=4, first=True), ["act_first", "act_done"])
        self.assertEqual(self.c(kind="act", act=4, fastest=True, record=True), ["act_record", "act_first", "act_done"])
        self.assertEqual(self.c(True, kind="act", act=4), ["act_together", "act_done"])
        self.assertEqual(self.c(kind="act", act=11, place=1), ["campaign_win", "campaign_done"])
        self.assertEqual(self.c(kind="act", act=11, place=3), ["campaign_done"])

    def test_levels_deaths_endgame(self):
        self.assertEqual(self.c(kind="level", level=90), ["level_milestone", "level_any"])
        self.assertEqual(self.c(kind="level", level=33), ["level_any"])
        self.assertEqual(self.c(kind="death", run="boss", boss="Sirus"), ["death_boss", "death"])
        self.assertEqual(self.c(kind="death", run="map", tier=16), ["death_map", "death"])
        self.assertEqual(self.c(kind="death", run="map", tier=5), ["death"])
        self.assertEqual(self.c(kind="boss", boss="Uber Sirus"), ["boss_uber", "boss_start"])
        self.assertEqual(self.c(kind="boss", boss="Sirus"), ["boss_start"])
        self.assertEqual(self.c(kind="map", tier=16), ["map_start"])
        self.assertEqual(self.c(kind="map", tier=15), [])
        self.assertEqual(self.c(kind="reset"), ["new_char"])
        self.assertEqual(self.c(kind="zone"), [])


class PickTest(unittest.TestCase):
    def test_most_specific_with_a_sound_wins(self):
        s = cfg()
        ev = {"kind": "death", "ts": 1, "players": ["Kolby"], "boss": "Sirus", "run": "boss"}
        out = snd.pick(["death_boss", "death"], ev, s)
        self.assertEqual((out["key"], out["src"], out["vol"]), ("death_boss", "/static/sounds/doom.wav", 0.8))
        self.assertNotIn("say", out)
        # Specific line silenced -> falls back to the generic one.
        s["sounds"]["events"]["death_boss"]["sound"] = None
        self.assertEqual(snd.pick(["death_boss", "death"], ev, s)["key"], "death")
        # Uber line not set: the boss sound plays.
        self.assertEqual(snd.pick(["boss_uber", "boss_start"], {"boss": "Uber Sirus"}, s)["key"], "boss_start")

    def test_voice_and_quiet(self):
        s = cfg()
        s["sounds"]["events"]["act_first"].update(sound=None, tts=True)
        out = snd.pick(["act_first"], {"act": 4, "players": ["Kolby", "Mira"], "first": True}, s)
        self.assertEqual((out["src"], out["say"]), (None, "Kolby and Mira finished act 3 first"))
        s["sounds"]["quiet"] = True
        self.assertIsNone(snd.pick(["act_first"], {"act": 4}, s))
        self.assertIsNone(snd.pick(["act_done"], {"act": 4}, cfg()))       # off by default

    def test_uploaded_sound_url(self):
        self.assertEqual(snd.url_of("abc.mp3"), "/sounds/abc.mp3")


class RecordFlagTest(unittest.TestCase):
    def test_new_fastest_is_marked_as_a_record(self):
        rules = RaceRules()
        s = settings_mod.clean({"clock": {"mode": "personal"}})
        ev = {"kind": "act", "act": 3, "ts": time.time()}
        new, _, _ = rules.process(ev, "Mira", {"state": {}}, [], s,
                                  personal={"own": 900, "best": ("Kolby", 1000), "others": [1000]})
        self.assertTrue(new["fastest"] and new["record"])
        self.assertEqual(snd.candidates(new, s)[0], "act_record")
        ev = {"kind": "act", "act": 4, "ts": time.time()}
        new, _, _ = rules.process(ev, "Mira", {"state": {}}, [], s, personal={"own": 900, "best": None, "others": []})
        self.assertEqual(snd.candidates(new, s)[0], "act_first")


class LibraryTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()) / "sounds"
        self.lib = snd.Library(self.dir)

    def test_add_rename_delete(self):
        sid = self.lib.add(MP3, "Air horn.mp3")
        self.assertTrue(sid.endswith(".mp3") and (self.dir / sid).is_file())
        self.assertEqual(self.lib.listing()["files"][0]["name"], "Air horn")
        self.assertEqual(self.lib.add(MP3, "copy.mp3", "Horn"), sid)        # same bytes: one copy
        self.assertEqual(len(self.lib.items), 1)
        self.lib.rename(sid, "  Big horn ")
        self.assertEqual(snd.Library(self.dir).items[sid]["name"], "Big horn")   # saved in library.json
        self.assertIn(sid, self.lib.ids())
        self.assertIn("builtin:chime", self.lib.ids())
        self.lib.delete(sid)
        self.assertFalse((self.dir / sid).exists())
        with self.assertRaises(KeyError):
            self.lib.delete(sid)

    def test_rejections(self):
        with self.assertRaisesRegex(ValueError, "isn't an MP3"):
            self.lib.add(b"<html>nope</html>" * 20, "page.mp3")
        with self.assertRaisesRegex(ValueError, "2 MB"):
            self.lib.add(MP3 + b"\x00" * snd.MAX_FILE, "big.mp3")
        with self.assertRaisesRegex(ValueError, "empty"):
            self.lib.add(b"", "x.mp3")

    def test_sniff(self):
        self.assertEqual(snd.sniff(MP3), ".mp3")
        self.assertEqual(snd.sniff(b"\xff\xfb\x90\x00"), ".mp3")
        self.assertEqual(snd.sniff(WAV), ".wav")
        self.assertEqual(snd.sniff(b"OggS\x00\x02"), ".ogg")
        self.assertEqual(snd.sniff(b"\x00\x00\x00\x20ftypM4A "), ".m4a")
        self.assertIsNone(snd.sniff(b"hello world!"))

    def test_rescan_picks_up_dropped_files(self):
        self.dir.mkdir(parents=True)
        (self.dir / "victory.wav").write_bytes(WAV)
        (self.dir / "notes.txt").write_text("hi")
        (self.dir / "fake.mp3").write_bytes(b"not audio at all")
        self.lib.scan()
        self.assertEqual(list(self.lib.items), ["victory.wav"])
        self.assertEqual(self.lib.items["victory.wav"]["name"], "victory")
        self.assertEqual(len(self.lib.skipped), 2)
        self.assertEqual(self.lib.path("../hub.py"), None)                   # only library files are served


class HubSoundTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        import hub as hub_mod
        tmp = Path(tempfile.mkdtemp())
        self.hub = hub_mod.Hub(0, tmp / "state.json", tmp / "sounds")
        app = web.Application(client_max_size=snd.MAX_FILE + 256 * 1024)
        app.add_routes([web.get("/ws/agent", self.hub.ws_agent), web.get("/ws/view", self.hub.ws_view),
                        web.post("/api/settings", self.hub.api_settings_post),
                        web.post("/api/race", self.hub.api_race),
                        web.post("/api/sounds", self.hub.api_sounds_upload),
                        web.delete("/api/sounds/{sid}", self.hub.api_sound_delete),
                        web.get("/sounds/{sid}", self.hub.sound_file)])
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def drain(self, view, quiet=0.3):
        got = []
        while True:
            try:
                got.append(json.loads((await view.receive(timeout=quiet)).data))
            except asyncio.TimeoutError:
                return got

    async def test_sounds_reach_the_tv(self):
        view = await self.client.ws_connect("/ws/view")
        full = json.loads((await view.receive()).data)
        self.assertIn("events", full["library"])
        agent = await self.client.ws_connect("/ws/agent")
        await agent.send_json({"type": "hello", "player": "Kolby", "sent_at": time.time()})
        await self.drain(view)

        # A boss fight: takeover on -> the sound rides on the takeover.
        await agent.send_json({"type": "event", "sent_at": time.time(),
                               "event": {"kind": "boss", "boss": "Sirus", "attempt": 1, "ts": time.time()}})
        msgs = await self.drain(view)
        moment = next(m["moment"] for m in msgs if m["type"] == "moment")
        self.assertEqual(moment["sound"]["key"], "boss_start")
        self.assertEqual(moment["sound"]["players"], ["Kolby"])
        self.assertNotIn("sound", [m["type"] for m in msgs])

        # A campaign death: no takeover (every_death is off) -> a sound on its own.
        await agent.send_json({"type": "event", "sent_at": time.time(),
                               "event": {"kind": "death", "ts": time.time(), "zone": "The Coast"}})
        msgs = await self.drain(view)
        sound = next(m["sound"] for m in msgs if m["type"] == "sound")
        self.assertEqual((sound["key"], sound["src"]), ("death", "/static/sounds/thud.wav"))

        # An old event (replayed log, late reconnect): no sound.
        await agent.send_json({"type": "event", "sent_at": time.time(),
                               "event": {"kind": "death", "ts": time.time() - 600, "zone": "The Coast"}})
        msgs = await self.drain(view)
        self.assertNotIn("sound", [m["type"] for m in msgs])

        # Quiet mode: nothing.
        await self.client.post("/api/settings", json={"sounds": {"quiet": True}})
        await self.drain(view)
        await agent.send_json({"type": "event", "sent_at": time.time(),
                               "event": {"kind": "death", "ts": time.time(), "zone": "The Coast"}})
        msgs = await self.drain(view)
        self.assertNotIn("sound", [m["type"] for m in msgs])

        # Race reset: the race-start sound.
        await self.client.post("/api/settings", json={"sounds": {"quiet": False}})
        await self.client.post("/api/race", json={"action": "reset_all"})
        msgs = await self.drain(view)
        self.assertIn("race_start", [m["sound"]["key"] for m in msgs if m["type"] == "sound"])
        await agent.close()
        await view.close()

    async def test_upload_use_and_delete(self):
        from aiohttp import FormData
        fd = FormData()
        fd.add_field("file", MP3, filename="horn.mp3", content_type="audio/mpeg")
        fd.add_field("name", "Air horn")
        resp = await self.client.post("/api/sounds", data=fd)
        self.assertEqual(resp.status, 200)
        sid = (await resp.json())["id"]
        self.assertEqual((await (await self.client.get(f"/sounds/{sid}")).read()), MP3)

        resp = await self.client.post("/api/settings", json={"sounds": {"events": {"death": {"sound": sid}}}})
        self.assertEqual((await resp.json())["sounds"]["events"]["death"]["sound"], sid)

        fd = FormData()
        fd.add_field("file", b"<html></html>" * 30, filename="page.mp3")
        resp = await self.client.post("/api/sounds", data=fd)
        self.assertEqual(resp.status, 400)
        self.assertIn("isn't an MP3", await resp.text())

        fd = FormData()
        fd.add_field("file", io.BytesIO(MP3 + b"\x00" * snd.MAX_FILE), filename="big.mp3")
        resp = await self.client.post("/api/sounds", data=fd)
        self.assertIn(resp.status, (400, 413))

        # Deleting a sound in use: the event goes silent.
        resp = await self.client.delete(f"/api/sounds/{sid}")
        self.assertEqual(resp.status, 200)
        self.assertIsNone(self.hub.settings["sounds"]["events"]["death"]["sound"])
        self.assertEqual((await self.client.get(f"/sounds/{sid}")).status, 404)


if __name__ == "__main__":
    unittest.main()
