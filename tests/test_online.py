"""Online mode: the room key, join links, and staying robust on internet connections.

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

import access  # noqa: E402
import agent as agent_mod  # noqa: E402
import hub as hub_mod  # noqa: E402
import tunnel as tunnel_mod  # noqa: E402


class JoinLinkTest(unittest.TestCase):
    def test_parse_hub(self):
        cases = {
            "192.168.1.20:8765": ("ws://192.168.1.20:8765/ws/agent", None),
            "http://192.168.1.20:8765/?key=abc": ("ws://192.168.1.20:8765/ws/agent", "abc"),
            "https://foo-bar.trycloudflare.com/?key=k2": ("wss://foo-bar.trycloudflare.com/ws/agent", "k2"),
            ' "https://foo.example/tv?key=k3&x=1" ': ("wss://foo.example/ws/agent", "k3"),
            "https://foo.example/": ("wss://foo.example/ws/agent", None),
        }
        for text, want in cases.items():
            self.assertEqual(access.parse_hub(text), want, text)

    def test_looks_like_hub(self):
        for ok in ("https://x.trycloudflare.com/?key=a", "10.0.0.5:8765", '"http://h:1/"'):
            self.assertTrue(access.looks_like_hub(ok), ok)
        for bad in ("", "hello", "https://", "host:port"):
            self.assertFalse(access.looks_like_hub(bad), bad)

    def test_key_and_link(self):
        k = access.new_key()
        self.assertEqual(len(k), 12)
        self.assertTrue(set(k) <= set(access.ALPHABET))
        self.assertNotEqual(k, access.new_key())
        self.assertEqual(access.join_link("https://h.example/", k), f"https://h.example/?key={k}")
        self.assertFalse(access.same(None, k))
        self.assertFalse(access.same("", None))
        self.assertTrue(access.same(k, k))


class KeyStorageTest(unittest.TestCase):
    def test_key_survives_restart_and_can_be_replaced(self):
        state = Path(tempfile.mkdtemp()) / "state.json"
        h = hub_mod.Hub(0, state)
        self.assertIsNone(h.key)                      # LAN mode by default
        self.assertNotIn("key", h.beacon_info())
        key = h.go_online("https://h.example/")
        self.assertEqual(h.beacon_info()["key"], key)
        self.assertEqual(hub_mod.Hub(0, state).go_online(), key)      # same join link after a restart
        again = hub_mod.Hub(0, state)
        self.assertNotEqual(again.go_online(new_key=True), key)
        lan = hub_mod.Hub(0, state)                   # started without --online: no key asked
        self.assertIsNone(lan.key)


class HubAccessTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from aiohttp.test_utils import TestClient, TestServer
        tmp = Path(tempfile.mkdtemp())
        self.hub = hub_mod.Hub(0, tmp / "state.json", tmp / "sounds", tmp / "guides")
        self.client = TestClient(TestServer(hub_mod.make_app(self.hub)))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()

    async def test_lan_mode_is_open(self):
        self.assertEqual((await self.client.get("/api/zones")).status, 200)
        self.assertEqual((await self.client.get("/tv")).status, 200)
        ws = await self.client.ws_connect("/ws/view")
        self.assertEqual(json.loads((await ws.receive()).data)["type"], "full")
        await ws.close()

    async def test_online_needs_the_key(self):
        key = self.hub.go_online()
        c = self.client
        self.assertEqual((await c.get("/api/zones")).status, 401)
        self.assertEqual((await c.post("/api/race", json={"action": "reset_all"})).status, 401)
        page = await c.get("/tv")
        self.assertEqual(page.status, 401)
        self.assertIn("Room key", await page.text())
        wrong = await c.get("/?key=nope")
        self.assertIn("not right", await wrong.text())
        self.assertEqual((await c.get("/static/app/index.html")).status, 200)   # app code stays open
        with self.assertRaises(Exception):
            await c.ws_connect("/ws/view")
        with self.assertRaises(Exception):
            await c.ws_connect("/ws/agent")
        # An agent: the key in a header.
        self.assertEqual((await c.get("/api/zones", headers={access.HEADER: key})).status, 200)
        agent = await c.ws_connect("/ws/agent", headers={access.HEADER: key})
        await agent.send_json({"type": "hello", "player": "Kolby", "sent_at": time.time()})
        self.assertEqual((await agent.receive_json())["type"], "clock")
        await agent.close()

    async def test_join_link_sets_a_cookie_and_cleans_the_address(self):
        key = self.hub.go_online()
        c = self.client
        resp = await c.get(f"/tv?key={key}&scene=race", allow_redirects=False)
        self.assertEqual(resp.status, 302)
        self.assertEqual(resp.headers["Location"], "/tv?scene=race")
        cookie = resp.cookies[access.COOKIE]
        self.assertEqual(cookie.value, key)
        self.assertTrue(cookie["httponly"])
        self.assertFalse(cookie["secure"])                     # plain http on the LAN
        # The browser now gets everything with the cookie alone.
        self.assertEqual((await c.get("/tv")).status, 200)
        self.assertEqual((await c.get("/api/zones")).status, 200)
        ws = await c.ws_connect("/ws/view")
        self.assertEqual(json.loads((await ws.receive()).data)["type"], "full")
        await ws.close()
        # A new key: the old cookie no longer opens anything.
        self.hub.go_online(new_key=True)
        self.assertEqual((await c.get("/api/zones")).status, 401)

    async def test_cookie_is_secure_behind_an_https_tunnel(self):
        key = self.hub.go_online("https://h.example")
        resp = await self.client.get(f"/?key={key}", allow_redirects=False,
                                     headers={"X-Forwarded-Proto": "https"})
        self.assertTrue(resp.cookies[access.COOKIE]["secure"])
        full = await (await self.client.get("/api/state", headers={access.HEADER: key})).json()
        self.assertEqual(full["hub_url"], "https://h.example")


class _StuckWS:
    """A screen whose connection stopped reading."""
    def __init__(self):
        self.closed = False

    async def send_str(self, _data):
        await asyncio.sleep(3600)

    async def close(self):
        self.closed = True


class RobustnessTest(unittest.IsolatedAsyncioTestCase):
    async def test_a_stuck_screen_never_holds_up_the_others(self):
        h = hub_mod.Hub(0, Path(tempfile.mkdtemp()) / "state.json")
        stuck, fine = _StuckWS(), _StuckWS()
        h.views[stuck] = asyncio.Queue(2)
        h.views[fine] = asyncio.Queue(100)
        t0 = time.monotonic()
        for i in range(5):
            await h.broadcast({"type": "x", "i": i})
        self.assertLess(time.monotonic() - t0, 0.5)      # broadcasting never waits for a screen
        self.assertNotIn(stuck, h.views)                 # fell behind: dropped, it reconnects
        await asyncio.sleep(0)
        self.assertTrue(stuck.closed)
        self.assertEqual(h.views[fine].qsize(), 5)

    async def test_sender_closes_a_stuck_screen(self):
        old = hub_mod.SEND_TIMEOUT
        hub_mod.SEND_TIMEOUT = 0.05
        try:
            ws, q = _StuckWS(), asyncio.Queue()
            q.put_nowait("{}")
            await asyncio.wait_for(hub_mod.Hub._sender(ws, q), 1)
            self.assertTrue(ws.closed)
        finally:
            hub_mod.SEND_TIMEOUT = old

    async def test_agent_keeps_events_when_the_connection_drops(self):
        tmp = Path(tempfile.mkdtemp()) / "Client.txt"
        tmp.write_text("", encoding="utf-8")
        a = agent_mod.Agent({"log": str(tmp), "player": "Kolby", "game": "poe1"})
        a.pending.extend([{"text": "one"}, {"text": "two"}])

        class Broken:
            closed = False

            async def send_json(self, _msg):
                raise ConnectionResetError("gone")

        with self.assertRaises(ConnectionResetError):
            await a._pump(Broken())
        self.assertEqual([e["text"] for e in a.pending], ["one", "two"])



FAKE_CLOUDFLARED = """
import random, sys, time
print("INF Requesting new quick Tunnel on trycloudflare.com...", file=sys.stderr, flush=True)
if "--no-url" in sys.argv:
    sys.exit(1)
name = "-".join(random.choice(["alpha", "brave", "cedar", "delta"]) + str(random.randint(0, 999)) for _ in range(3))
print("INF |  https://%s.trycloudflare.com  |" % name, file=sys.stderr, flush=True)
time.sleep(float(sys.argv[1]))
"""


class TunnelTest(unittest.IsolatedAsyncioTestCase):
    def fake(self, *args):
        script = Path(tempfile.mkdtemp()) / "fake_cloudflared.py"
        script.write_text(FAKE_CLOUDFLARED, encoding="utf-8")
        return [sys.executable, str(script), *args]

    async def test_reads_the_address(self):
        t = tunnel_mod.Tunnel(0, None, self.fake("30"))
        url = await t.start()
        self.assertRegex(url, r"^https://[a-z0-9-]+\.trycloudflare\.com$")
        await t.stop()
        self.assertIsNone(t.proc)

    async def test_no_address_is_an_error(self):
        t = tunnel_mod.Tunnel(0, None, self.fake("0", "--no-url"))
        with self.assertRaises(RuntimeError):
            await t.start()

    async def test_restarts_with_a_new_address(self):
        urls = []
        old = tunnel_mod.RESTART_DELAY
        tunnel_mod.RESTART_DELAY = 0
        t = tunnel_mod.Tunnel(0, urls.append, self.fake("0.3"))   # cloudflared "crashes" after 0.3 s
        task = asyncio.ensure_future(t.keep_running())
        try:
            for _ in range(100):
                if len(urls) >= 2:
                    break
                await asyncio.sleep(0.1)
        finally:
            tunnel_mod.RESTART_DELAY = old
            await t.stop()
            task.cancel()
        self.assertGreaterEqual(len(urls), 2)


class AgentNewLinkTest(unittest.IsolatedAsyncioTestCase):
    async def test_pasted_link_is_used_and_saved(self):
        tmp = Path(tempfile.mkdtemp())
        log = tmp / "Client.txt"
        log.write_text("", encoding="utf-8")
        old = agent_mod.CONFIG
        agent_mod.CONFIG = tmp / "agent_config.json"
        try:
            a = agent_mod.Agent({"log": str(log), "player": "Kolby", "game": "poe1",
                                 "hub": "https://old.trycloudflare.com/?key=abc"})
            a.use_link("https://new.trycloudflare.com/?key=abc")
            self.assertTrue(a.relink.is_set())
            saved = json.loads(agent_mod.CONFIG.read_text(encoding="utf-8"))
            self.assertEqual(saved["hub"], "https://new.trycloudflare.com/?key=abc")
            self.assertEqual(await a.discover(), "https://new.trycloudflare.com/?key=abc")
        finally:
            agent_mod.CONFIG = old


if __name__ == "__main__":
    unittest.main()
