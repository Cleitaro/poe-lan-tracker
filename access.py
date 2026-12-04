"""Online mode: the room key and the join link.

LAN mode (the default) has no key: everything is open to the local network, as before.
In online mode the hub has a room key, and every page, API call, WebSocket, sound and
guide picture needs it:
  - browsers open the join link once (`/?key=…`); the hub keeps the key in a cookie
    and removes it from the address bar;
  - agents send it in the X-Room-Key header (they take it from the join link, or from
    the LAN beacon).
The app's own code (/static/) stays open: it holds nothing about the race.
"""
from __future__ import annotations

import hmac
import secrets
from urllib.parse import parse_qs, urlsplit

from aiohttp import web

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"   # no 0/o, 1/l/i: easy to read out loud
KEY_LEN = 12
COOKIE = "poe_key"
HEADER = "X-Room-Key"
COOKIE_AGE = 365 * 24 * 3600
OPEN_PREFIXES = ("/static/",)
DATA_PREFIXES = ("/api/", "/ws/", "/sounds/", "/guides/img/")


def new_key() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(KEY_LEN))


def same(given: str | None, key: str | None) -> bool:
    return bool(given) and bool(key) and hmac.compare_digest(given.encode(), key.encode())


def join_link(base: str, key: str | None) -> str:
    """The address to share: `base/?key=…` (just `base/` without a key)."""
    base = base.rstrip("/")
    return f"{base}/?key={key}" if key else f"{base}/"


def parse_hub(text: str) -> tuple[str, str | None]:
    """What an agent was given → (WebSocket URL, key).

    Accepts `host:port` (LAN), `http://host:port/?key=…` and `https://name/?key=…`
    (any page of the dashboard works: only the address and the key are used)."""
    text = text.strip().strip('"').strip()
    if "://" not in text:
        return f"ws://{text.rstrip('/')}/ws/agent", None
    u = urlsplit(text)
    scheme = "wss" if u.scheme in ("https", "wss") else "ws"
    key = (parse_qs(u.query).get("key") or [None])[0]
    return f"{scheme}://{u.netloc}/ws/agent", key


def looks_like_hub(text: str) -> bool:
    """A pasted line that could be a join link or a host:port."""
    text = text.strip().strip('"')
    if "://" in text:
        return bool(urlsplit(text).netloc)
    host, _, port = text.rpartition(":")
    return bool(host) and port.isdigit()


def _secure(request: web.Request) -> bool:
    # Behind a tunnel the hub itself speaks plain HTTP; the tunnel says the visitor used HTTPS.
    return request.secure or request.headers.get("X-Forwarded-Proto", "").lower() == "https"


def _without_key(request: web.Request) -> str:
    query = [(k, v) for k, v in request.query.items() if k != "key"]
    rel = request.rel_url.with_query(query)
    return str(rel) or "/"


def key_page(wrong: bool) -> web.Response:
    msg = ('<p class="err">That key is not right. Ask the host for the join link.</p>'
           if wrong else "<p>This tracker is in online mode. Open the join link the host shared, "
                         "or type the room key.</p>")
    body = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Room key · Exile LAN Tracker</title>
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: #0f0e0c;
         color: #e8e2d4; font: 16px/1.5 system-ui, sans-serif; }}
  form {{ box-sizing: border-box; width: min(400px, 92vw); padding: 28px; border: 1px solid #3a352c; border-radius: 10px; background: #1a1814; }}
  h1 {{ margin: 0 0 8px; font-size: 20px; color: #e2b45a; }}
  p {{ margin: 0 0 16px; color: #b9b1a0; }} .err {{ color: #e0675f; }}
  input {{ box-sizing: border-box; width: 100%; padding: 10px 12px; font: inherit; letter-spacing: .08em;
          color: inherit; background: #0f0e0c; border: 1px solid #3a352c; border-radius: 6px; }}
  button {{ margin-top: 12px; width: 100%; padding: 10px; font: inherit; font-weight: 600; color: #0f0e0c;
           background: #e2b45a; border: 0; border-radius: 6px; cursor: pointer; }}
</style></head>
<body><form method="get" action="">
  <h1>Room key</h1>
  {msg}
  <input name="key" autocomplete="off" autocapitalize="off" spellcheck="false" autofocus
         aria-label="Room key" placeholder="12 letters and digits">
  <button type="submit">Open the tracker</button>
</form></body></html>"""
    return web.Response(status=401, text=body, content_type="text/html")


def middleware(get_key):
    """aiohttp middleware: with a key (online mode), nothing but /static/ opens without it.

    `get_key()` returns the room key, or None for LAN mode (everything open)."""
    @web.middleware
    async def check(request: web.Request, handler):
        key = get_key()
        if key is None or request.path.startswith(OPEN_PREFIXES):
            return await handler(request)
        from_query = request.query.get("key")
        given = from_query or request.headers.get(HEADER) or request.cookies.get(COOKIE)
        if same(given, key):
            if from_query and request.method == "GET" and not request.path.startswith(DATA_PREFIXES):
                # A join link: remember the key in this browser, and take it out of the address bar.
                resp = web.Response(status=302, headers={"Location": _without_key(request)})
            else:
                resp = await handler(request)
            if request.cookies.get(COOKIE) != key and not request.path.startswith("/ws/"):
                resp.set_cookie(COOKIE, key, max_age=COOKIE_AGE, httponly=True, samesite="Lax",
                                secure=_secure(request), path="/")
            return resp
        if request.path.startswith(DATA_PREFIXES):
            raise web.HTTPUnauthorized(text="room key needed: open the join link again")
        return key_page(wrong=bool(from_query))
    return check
