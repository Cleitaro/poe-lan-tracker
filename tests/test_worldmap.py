"""World maps: pictures, pins and framing (static/maps/), and the editor's routes.

    python -m unittest discover -s tests -v
"""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import games  # noqa: E402
import hub as hub_mod  # noqa: E402
import worldmap  # noqa: E402


def jpeg(w: int, h: int, note: bytes = b"") -> bytes:
    """Just enough of a JPEG to have a size: a comment, then a frame header."""
    return (b"\xff\xd8\xff\xfe" + struct.pack(">H", 2 + len(note)) + note
            + b"\xff\xc2" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00\xff\xd9")


class PictureTest(unittest.TestCase):
    def test_jpeg_size(self):
        self.assertEqual(worldmap.jpeg_size(jpeg(1920, 1200, b"hello")), (1920, 1200))
        for bad in (b"", b"\xff\xd8", b"\x89PNG\r\n\x1a\n" + b"0" * 40, b"\xff\xd8" + b"0" * 40, jpeg(0, 100)):
            self.assertIsNone(worldmap.jpeg_size(bad))

    def test_crop_has_one_shape_and_stays_inside(self):
        self.assertAlmostEqual(worldmap.RATIO, 3310 / 1534)
        self.assertEqual(worldmap.clean_crop(None, (3310, 1534)), [0, 0, 1])
        for got, want in zip(worldmap.clean_crop(None, (2560, 1186)), (0, 0, 1)):       # scaled down by the editor
            self.assertAlmostEqual(got, want, delta=0.001)
        self.assertEqual(worldmap.clean_crop(None, (1920, 1200)), [0, 0.1292, 1])        # taller: top and bottom go
        x, y, w = worldmap.clean_crop(None, (3840, 1080))                                # wider: the sides go
        self.assertEqual(y, 0)
        self.assertAlmostEqual(w * 3840 / 1080, worldmap.RATIO, places=2)
        self.assertAlmostEqual(2 * x + w, 1, places=3)
        self.assertEqual(worldmap.clean_crop([0.9, 0.9, 0.5], (1920, 1200)), [0.5, 0.6292, 0.5])
        self.assertEqual(worldmap.clean_crop([0, 0, 0.01], (1920, 1080))[2], worldmap.MIN_CROP)
        for bad in ("x", [1, 2], [None, 0, 1], [True, 0, 1], [float("nan"), 0, 1]):
            self.assertEqual(worldmap.clean_crop(bad, (3310, 1534)), [0, 0, 1])

    def test_pin(self):
        self.assertEqual(worldmap.clean_pin([0.123456, 1]), [0.1235, 1.0])
        for bad in (None, [0.5], [0.5, 1.1], [-0.1, 0], ["a", 0], [float("nan"), 0], {"x": 1}):
            self.assertIsNone(worldmap.clean_pin(bad))


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()) / "maps"
        self.maps = worldmap.WorldMaps(self.dir, edit=True)

    def test_zones_cover_the_campaign_once(self):
        zones = worldmap.WorldMaps.zones("poe2")
        g = games.get("poe2")
        needed = [z["id"] for act in zones.values() for z in act if not z["optional"]]
        self.assertEqual(sorted(needed), sorted(g.zones))
        trials = {z["id"] for act in zones.values() for z in act if z["optional"]}
        self.assertIn("G2_13", trials)          # Trial of the Sekhemas
        self.assertNotIn("G4_8b", needed)       # a second layout of Arastas: same place on the map

    def test_pins_are_kept_and_changed_one_at_a_time(self):
        m = self.maps
        m.update("poe2", "1", {"pins": {"G1_4": [0.5, 0.53], "G1_town": [0.82, 0.7]}})
        m.update("poe2", "1", {"pins": {"G1_10": "off"}})
        m.update("poe2", "1", {"pins": {"G1_town": None}})
        again = worldmap.WorldMaps(self.dir).maps["poe2"]["1"]
        self.assertEqual(again["pins"], {"G1_4": [0.5, 0.53]})
        self.assertEqual(again["off"], ["G1_10"])
        m.update("poe2", "1", {"pins": {"G1_10": [0.1, 0.2]}})       # on the map after all
        self.assertEqual(m.maps["poe2"]["1"]["off"], [])
        self.assertIn('"G1_4": [0.5, 0.53]', (self.dir / "poe2.json").read_text(encoding="utf-8"))

    def test_bad_changes_are_refused_and_change_nothing(self):
        m = self.maps
        m.update("poe2", "1", {"pins": {"G1_4": [0.5, 0.5]}})
        for body in ({"pins": {"G1_4": [2, 0]}}, {"pins": {"G2_1": [0.5, 0.5]}}, {"pins": [1]},
                     {"pins": {"G1_4": None, "nope": None}}, {"crop": [0, 0, 1]}):
            with self.assertRaises(ValueError):
                m.update("poe2", "1", body)
        for game, act in (("poe1", "1"), ("poe2", "7"), ("poe2", "../x")):
            with self.assertRaises(KeyError):
                m.update(game, act, {})
        self.assertEqual(m.maps["poe2"]["1"]["pins"], {"G1_4": [0.5, 0.5]})

    def test_abyss_areas_are_optional_places_of_act_2(self):
        zones = {act: {z["id"]: z for z in zs} for act, zs in worldmap.WorldMaps.zones("poe2").items()}
        for zid, name in (("Abyss_Intro", "Lightless Passage"), ("Abyss_Hub", "The Well of Souls")):
            self.assertEqual((zones["2"][zid]["name"], zones["2"][zid]["optional"]), (name, True))
            self.assertEqual([act for act in zones if zid in zones[act]], ["2"])
        self.maps.update("poe2", "2", {"pins": {"Abyss_Hub": [0.5, 0.5]}})
        self.assertEqual(worldmap.WorldMaps(self.dir).maps["poe2"]["2"]["pins"], {"Abyss_Hub": [0.5, 0.5]})

    def test_new_picture_keeps_the_pins(self):
        m = self.maps
        m.set_image("poe2", "1", jpeg(1920, 1200))
        m.update("poe2", "1", {"pins": {"G1_4": [0.5, 0.5]}, "crop": [0.1, 0.1, 0.8]})
        first = m.maps["poe2"]["1"]["v"]
        m.set_image("poe2", "1", jpeg(2560, 1600))                    # same shape: same framing
        act = worldmap.WorldMaps(self.dir).maps["poe2"]["1"]
        self.assertEqual((act["size"], act["crop"], act["pins"]), ([2560, 1600], [0.1, 0.1, 0.8], {"G1_4": [0.5, 0.5]}))
        self.assertNotEqual(act["v"], first)                          # browsers load the new one
        m.set_image("poe2", "1", jpeg(1920, 1080))                    # another shape: framing starts over
        self.assertEqual(m.maps["poe2"]["1"]["crop"], [0, 0.088, 1])
        for bad in (b"nope", jpeg(400, 300)):
            with self.assertRaises(ValueError):
                m.set_image("poe2", "1", bad)

    def test_missing_picture_and_broken_file(self):
        self.maps.set_image("poe2", "1", jpeg(1920, 1200))
        self.maps.update("poe2", "1", {"pins": {"G1_4": [0.5, 0.5]}})
        (self.dir / "poe2" / "act1.jpg").unlink()
        act = worldmap.WorldMaps(self.dir).maps["poe2"]["1"]
        self.assertIsNone(act["image"])
        self.assertEqual(act["pins"], {"G1_4": [0.5, 0.5]})
        (self.dir / "poe2.json").write_text("{oops", encoding="utf-8")
        with self.assertLogs("maps", "WARNING"):
            broken = worldmap.WorldMaps(self.dir, edit=True)
        with self.assertRaises(ValueError):                           # never overwritten
            broken.update("poe2", "1", {"pins": {"G1_4": None}})
        self.assertEqual((self.dir / "poe2.json").read_text(encoding="utf-8"), "{oops")

    def test_the_trackers_own_maps_are_valid(self):
        folder = hub_mod.BASE / "static" / "maps"
        for g in worldmap.GAMES:
            if not (folder / f"{g}.json").is_file():
                continue
            raw = json.loads((folder / f"{g}.json").read_text(encoding="utf-8"))["acts"]
            zones = worldmap.WorldMaps.zones(g)
            self.assertEqual(worldmap.WorldMaps(folder).maps[g], raw)    # nothing dropped when loading
            for act, m in raw.items():
                known = {z["id"] for z in zones[act]}
                self.assertLessEqual({*m["pins"], *m["off"]}, known)


class RoutesTest(unittest.IsolatedAsyncioTestCase):
    async def start(self, edit: bool):
        from aiohttp.test_utils import TestClient, TestServer
        tmp = Path(tempfile.mkdtemp())
        hub = hub_mod.Hub(0, tmp / "state.json", maps_dir=tmp / "maps", edit_maps=edit)
        client = TestClient(TestServer(hub_mod.make_app(hub)))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        return client, tmp

    @staticmethod
    def form(data: bytes):
        from aiohttp import FormData
        f = FormData()
        f.add_field("file", data, filename="act.jpg", content_type="image/jpeg")
        return f

    async def test_read_only_without_the_option(self):
        c, tmp = await self.start(edit=False)
        self.assertEqual((await c.get("/map/edit")).status, 200)
        listing = await (await c.get("/api/maps")).json()
        self.assertFalse(listing["edit"])
        self.assertEqual(listing["ratio"], worldmap.RATIO)
        self.assertEqual((await c.post("/api/maps/poe2/1", json={"pins": {"G1_4": [0.5, 0.5]}})).status, 403)
        self.assertEqual((await c.post("/api/maps/poe2/1/image", data=self.form(jpeg(1920, 1200)))).status, 403)
        self.assertFalse((tmp / "maps").exists())

    async def test_editing(self):
        c, tmp = await self.start(edit=True)
        r = await c.post("/api/maps/poe2/1/image", data=self.form(jpeg(1920, 1200)))
        self.assertEqual(r.status, 200, await r.text())
        r = await c.post("/api/maps/poe2/1", json={"pins": {"G1_4": [0.5, 0.5]}})
        act = (await r.json())["games"]["poe2"]["maps"]["1"]
        self.assertEqual((act["image"], act["pins"]), ("act1.jpg", {"G1_4": [0.5, 0.5]}))
        self.assertTrue((tmp / "maps" / "poe2" / "act1.jpg").is_file())
        self.assertEqual((await c.post("/api/maps/poe2/9", json={})).status, 404)
        self.assertEqual((await c.post("/api/maps/poe2/1", json=[1])).status, 400)
        self.assertEqual((await c.post("/api/maps/poe2/1", data=b"x")).status, 400)
        self.assertEqual((await c.post("/api/maps/poe2/1/image", data=self.form(b"nope"))).status, 400)


if __name__ == "__main__":
    unittest.main()
