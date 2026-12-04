"""Tests for the leveling guides: builds, pictures, limits, copy/follow, export/import, API.

    python -m unittest discover -s tests -v
"""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import guides as g  # noqa: E402


def png(tag: bytes = b"a") -> bytes:
    return b"\x89PNG\r\n\x1a\n" + tag * 100


JPG = b"\xff\xd8\xff\xe0" + b"j" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"w" * 100


class GuidesTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()) / "guides"
        self.g = g.Guides(self.dir)

    def test_add_and_reload(self):
        b = self.g.create("Kolby")
        self.assertEqual(b["name"], "Kolby's leveling")
        a = self.g.add_picture(b["id"], "3", png(), "Tree")
        j = self.g.add_picture(b["id"], 3, JPG, "  Main links  ")
        self.assertEqual([(p["img"], p["caption"]) for p in b["acts"]["3"]], [(a, "Tree"), (j, "Main links")])
        again = g.Guides(self.dir)                                     # saved on disk
        self.assertEqual(again.build_for("Kolby")["acts"], b["acts"])
        self.assertIsNone(again.build_for("Mira"))
        self.assertEqual(self.g.path(a).read_bytes(), png())

    def test_version_1_file_still_loads(self):
        self.dir.mkdir(parents=True)
        (self.dir / "img").mkdir()
        (self.dir / "img" / "aaaaaaaaaaaa.png").write_bytes(png())
        (self.dir / "builds.json").write_text(json.dumps({"version": 1, "builds": [
            {"id": "kolby", "owner": "Kolby", "name": "Old", "acts": {"2": [{"img": "aaaaaaaaaaaa.png", "caption": "T"}]}}]}))
        gg = g.Guides(self.dir)
        self.assertEqual(gg.build_for("Kolby")["name"], "Old")
        self.assertEqual(gg.listing()["active"], {"Kolby": "kolby"})

    def test_same_picture_is_stored_once(self):
        self.g.add_picture(self.g.create("Kolby")["id"], "1", png(), "")
        self.g.add_picture(self.g.create("Mira")["id"], "2", png(), "")
        self.assertEqual(len(list((self.dir / "img").iterdir())), 1)

    def test_rejections(self):
        bid = self.g.create("Kolby")["id"]
        with self.assertRaisesRegex(ValueError, "isn't a PNG"):
            self.g.add_picture(bid, "1", b"<html>" * 30)
        with self.assertRaisesRegex(ValueError, "5 MB"):
            self.g.add_picture(bid, "1", png() + b"\x00" * g.MAX_FILE)
        with self.assertRaisesRegex(ValueError, "Act 1 to Act 10"):
            self.g.add_picture(bid, "11", png())
        with self.assertRaisesRegex(ValueError, "player name"):
            self.g.create("  ")
        with self.assertRaises(KeyError):
            self.g.add_picture("nope", "1", png())
        for i in range(g.MAX_PER_ACT):
            self.g.add_picture(bid, "2", png(bytes([65 + i])))
        with self.assertRaisesRegex(ValueError, "already has"):
            self.g.add_picture(bid, "2", WEBP)
        self.assertEqual(g.sniff(WEBP), ".webp")
        self.assertEqual(g.sniff(b"GIF89a....."), ".gif")

    def test_edit_reorder_delete(self):
        bid = self.g.create("Kolby")["id"]
        a = self.g.add_picture(bid, "3", png(b"a"), "Tree")
        b = self.g.add_picture(bid, "3", png(b"b"), "Links")
        c = self.g.add_picture(bid, "4", png(b"c"), "Act 4 tree")
        built = self.g.update(bid, {"name": "RF Juggernaut", "acts": {
            "3": [{"img": b, "caption": "Links (6L)"}, {"img": a, "caption": "Tree"},
                  {"img": "ffffffffffff.png", "caption": "not stored"}, {"img": "../../hub.py"}],
        }})
        self.assertEqual(built["name"], "RF Juggernaut")
        self.assertEqual([p["img"] for p in built["acts"]["3"]], [b, a])           # reordered, unknowns dropped
        self.assertEqual(built["acts"]["3"][0]["caption"], "Links (6L)")
        self.assertNotIn("4", built["acts"])                                      # left out = emptied
        self.assertIsNone(self.g.path(c))                                         # unused picture deleted
        self.assertIsNone(self.g.path("../builds.json"))
        self.g.delete(bid)
        self.assertIsNone(self.g.build_for("Kolby"))
        self.assertEqual(list((self.dir / "img").iterdir()), [])
        with self.assertRaises(KeyError):
            self.g.delete(bid)

    def test_several_builds_copy_and_follow(self):
        rf = self.g.create("Kolby", "RF Juggernaut")
        pic = self.g.add_picture(rf["id"], "1", png(), "Tree")
        backup = self.g.create("Kolby", "Backup")
        self.assertEqual(self.g.build_for("Kolby")["id"], rf["id"])               # the first stays followed
        self.g.set_active("Kolby", backup["id"])
        self.assertEqual(g.Guides(self.dir).build_for("Kolby")["id"], backup["id"])
        # Mira copies Kolby's build: her own copy, his stays as it is.
        mine = self.g.create("Mira", copy_from=rf["id"])
        self.assertEqual((mine["owner"], mine["name"]), ("Mira", "RF Juggernaut"))
        self.g.update(mine["id"], {"acts": {}})
        self.assertEqual(self.g.get(rf["id"])["acts"]["1"][0]["img"], pic)
        self.assertIsNotNone(self.g.path(pic))                                    # still used by Kolby
        with self.assertRaisesRegex(ValueError, "belongs to Kolby"):
            self.g.set_active("Mira", rf["id"])
        # Same name twice for one player: numbered.
        self.assertEqual(self.g.create("Kolby", "Backup")["name"], "Backup (2)")
        # Deleting the followed build: another one is followed.
        self.g.delete(backup["id"])
        self.assertIn(self.g.build_for("Kolby")["id"], {b["id"] for b in self.g.builds_of("Kolby")})
        for i in range(g.MAX_BUILDS - len(self.g.builds_of("Kolby"))):
            self.g.create("Kolby", f"B{i}")
        with self.assertRaisesRegex(ValueError, "already has 10 builds"):
            self.g.create("Kolby", "One more")

    def test_export_import(self):
        rf = self.g.create("Kolby", "RF Juggernaut")
        a = self.g.add_picture(rf["id"], "1", png(b"a"), "Tree")
        self.g.add_picture(rf["id"], "2", png(b"b"), "Links")
        self.g.add_picture(rf["id"], "3", png(b"a"), "Same tree again")
        data = self.g.export(rf["id"])
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(sorted(z.namelist())[0], "build.json")
            self.assertEqual(len(z.namelist()), 3)                                # 2 distinct pictures
        other = g.Guides(Path(tempfile.mkdtemp()) / "guides")                     # another hub
        b = other.import_zip("Kolby", data)
        self.assertEqual((b["name"], b["owner"]), ("RF Juggernaut", "Kolby"))
        self.assertEqual([p["caption"] for p in b["acts"]["3"]], ["Same tree again"])
        self.assertEqual(other.path(a).read_bytes(), png(b"a"))
        self.assertEqual(other.import_zip("Kolby", data)["name"], "RF Juggernaut (2)")

    def test_bad_imports(self):
        with self.assertRaisesRegex(ValueError, "isn't a guide"):
            self.g.import_zip("Kolby", b"not a zip")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("build.json", json.dumps({"format": g.ZIP_FORMAT, "name": "Evil", "acts": {
                "1": [{"img": "../../../hub.py"}, {"img": "aaaaaaaaaaaa.png"}, {"img": "bbbbbbbbbbbb.png"}]}}))
            z.writestr("img/aaaaaaaaaaaa.png", b"<script>not a picture</script>")
            z.writestr("img/bbbbbbbbbbbb.png", png(b"z"))
            z.writestr("../evil.txt", "nope")
        b = self.g.import_zip("Kolby", buf.getvalue())
        self.assertEqual(len(b["acts"]["1"]), 1)                                  # only the real picture
        self.assertFalse((self.dir.parent / "evil.txt").exists())
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("build.json", json.dumps({"format": g.ZIP_FORMAT, "acts": {}}))
        with self.assertRaisesRegex(ValueError, "no pictures"):
            self.g.import_zip("Kolby", buf.getvalue())

    def test_missing_picture_files_are_dropped_on_load(self):
        bid = self.g.create("Kolby")["id"]
        a = self.g.add_picture(bid, "1", png(), "Tree")
        (self.dir / "img" / a).unlink()
        self.assertEqual(g.Guides(self.dir).build_for("Kolby")["acts"], {})


class HubGuideTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        import hub as hub_mod
        tmp = Path(tempfile.mkdtemp())
        self.hub = hub_mod.Hub(0, tmp / "state.json", tmp / "sounds", tmp / "guides")
        h = self.hub
        app = web.Application(client_max_size=g.MAX_FILE + 256 * 1024)
        app.add_routes([web.get("/guide/{name}", h.index),
                        web.get("/api/guides", h.api_guides_get),
                        web.post("/api/guides", h.api_guide_create),
                        web.post("/api/guides/active", h.api_guide_active),
                        web.post("/api/guides/import", h.api_guide_import),
                        web.post("/api/guides/b/{bid}", h.api_guide_update),
                        web.delete("/api/guides/b/{bid}", h.api_guide_delete),
                        web.post("/api/guides/b/{bid}/pictures", h.api_guide_picture),
                        web.get("/api/guides/b/{bid}/export", h.api_guide_export),
                        web.get("/guides/img/{name}", h.guide_image)])
        self.client = TestClient(TestServer(app))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def upload(self, url, data, **fields):
        from aiohttp import FormData
        fd = FormData()
        for k, v in fields.items():
            fd.add_field(k, str(v))
        fd.add_field("file", io.BytesIO(data), filename="file.bin")
        return await self.client.post(url, data=fd)

    async def test_api(self):
        self.assertEqual((await self.client.get("/guide/Kolby")).status, 200)    # the page itself
        bid = (await (await self.client.post("/api/guides", json={"owner": "Kolby Two", "name": "RF"})).json())["id"]
        resp = await self.upload(f"/api/guides/b/{bid}/pictures", png(), act=3, caption="Tree")
        self.assertEqual(resp.status, 200)
        out = await resp.json()
        img = out["img"]
        self.assertEqual(out["guides"]["active"], {"Kolby Two": bid})
        r = await self.client.get(f"/guides/img/{img}")
        self.assertEqual(await r.read(), png())
        self.assertIn("immutable", r.headers.get("Cache-Control", ""))

        resp = await self.upload(f"/api/guides/b/{bid}/pictures", b"not a picture" * 20, act=3)
        self.assertEqual(resp.status, 400)
        self.assertIn("isn't a PNG", await resp.text())
        self.assertEqual((await self.upload("/api/guides/b/nope/pictures", png(), act=1)).status, 404)

        resp = await self.client.post(f"/api/guides/b/{bid}", json={"acts": {"3": [{"img": img, "caption": "T"}]}})
        self.assertEqual((await resp.json())["guides"]["builds"][0]["acts"]["3"][0]["caption"], "T")
        self.assertEqual((await self.client.post(f"/api/guides/b/{bid}", json=[1])).status, 400)

        # copy, follow
        out = await (await self.client.post("/api/guides", json={"owner": "Kolby Two", "copy_from": bid})).json()
        copy = out["id"]
        await self.client.post("/api/guides/active", json={"player": "Kolby Two", "build": copy})
        self.assertEqual(self.hub.guides.build_for("Kolby Two")["id"], copy)
        self.assertEqual((await self.client.post("/api/guides/active", json={"player": "Mira", "build": copy})).status, 400)

        # export -> import for another player
        r = await self.client.get(f"/api/guides/b/{bid}/export")
        self.assertEqual(r.content_type, "application/zip")
        self.assertIn('filename="Kolby Two - RF.zip"', r.headers["Content-Disposition"])
        resp = await self.upload("/api/guides/import", await r.read(), owner="Mira")
        self.assertEqual(resp.status, 200)
        self.assertEqual(self.hub.guides.build_for("Mira")["acts"]["3"][0]["caption"], "T")
        self.assertEqual((await self.upload("/api/guides/import", b"nope", owner="Mira")).status, 400)

        for b in list(self.hub.guides.builds):
            self.assertEqual((await self.client.delete(f"/api/guides/b/{b}")).status, 200)
        self.assertEqual((await self.client.get(f"/guides/img/{img}")).status, 404)
        self.assertEqual((await self.client.delete(f"/api/guides/b/{bid}")).status, 404)
        self.assertEqual((await (await self.client.get("/api/guides")).json())["builds"], [])


if __name__ == "__main__":
    unittest.main()
