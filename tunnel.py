"""Online mode: a Cloudflare quick tunnel, so players outside the LAN can reach the hub.

`cloudflared` (Cloudflare's free program, only on the hub PC: `winget install
Cloudflare.cloudflared`) opens an https://….trycloudflare.com address that leads to this
hub. No account, no router setup, and the traffic is encrypted. The address changes each
time the tunnel starts; the hub prints the new join link (agents offer to paste it).
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import shutil
from pathlib import Path

log = logging.getLogger("tunnel")

URL_RE = re.compile(rb"https://[a-z0-9-]+\.trycloudflare\.com")
START_TIMEOUT = 45      # s to get an address from Cloudflare
RESTART_DELAY = 5       # s before starting again after the tunnel stopped
INSTALL_HINT = "winget install Cloudflare.cloudflared"


def find_cloudflared() -> str | None:
    """On the PATH, in the usual install folders, or next to hub.py."""
    found = shutil.which("cloudflared")
    if found:
        return found
    here = Path(__file__).resolve().parent
    for folder in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                   os.environ.get("LOCALAPPDATA")):
        if folder:
            p = Path(folder) / "cloudflared" / "cloudflared.exe"
            if p.is_file():
                return str(p)
    for name in ("cloudflared.exe", "cloudflared"):
        if (here / name).is_file():
            return str(here / name)
    return None


class Tunnel:
    """Runs `cloudflared tunnel --url http://localhost:<port>` and keeps it running.

    `on_url(url)` is called with each new public address (at start and after a restart)."""

    def __init__(self, port: int, on_url, command: list[str] | None = None):
        exe = None if command else find_cloudflared()
        self.command = command or [exe, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{port}"]
        self.on_url = on_url
        self.proc: asyncio.subprocess.Process | None = None
        self.url: str | None = None
        self._stopping = False

    async def start(self) -> str:
        """Start cloudflared and wait for its address (RuntimeError if none comes)."""
        self.proc = await asyncio.create_subprocess_exec(
            *self.command, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        try:
            url = await asyncio.wait_for(self._read_url(), START_TIMEOUT)
        except (asyncio.TimeoutError, RuntimeError):
            await self._kill()
            raise RuntimeError("Cloudflare gave no tunnel address (is this PC online?)")
        self.url = url
        asyncio.ensure_future(self._drain(self.proc))
        return url

    async def _read_url(self) -> str:
        while True:
            line = await self.proc.stderr.readline()
            if not line:
                raise RuntimeError("cloudflared stopped")
            m = URL_RE.search(line)
            if m:
                return m.group(0).decode()

    @staticmethod
    async def _drain(proc) -> None:
        # Keep reading cloudflared's messages: a full pipe would freeze it.
        while True:
            line = await proc.stderr.readline()
            if not line:
                break
            if b" ERR " in line:
                log.debug("cloudflared: %s", line.decode(errors="replace").strip())

    async def keep_running(self) -> None:
        """Start the tunnel, and start it again whenever it stops (the address then changes)."""
        while not self._stopping:
            if self.proc is None or self.proc.returncode is not None:
                try:
                    self.on_url(await self.start())
                except RuntimeError as e:
                    log.warning("%s; trying again in %d s", e, RESTART_DELAY * 6)
                    await asyncio.sleep(RESTART_DELAY * 6)
                    continue
            await self.proc.wait()
            if self._stopping:
                break
            log.warning("the tunnel stopped; starting a new one in %d s (new address)", RESTART_DELAY)
            await asyncio.sleep(RESTART_DELAY)

    async def stop(self) -> None:
        self._stopping = True
        await self._kill()

    async def _kill(self) -> None:
        proc, self.proc = self.proc, None
        if proc and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except asyncio.TimeoutError:
                proc.kill()
