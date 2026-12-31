"""Watches the assistant itself on the server and tells the user in plain words when something breaks and when it is back."""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx

log = logging.getLogger("alzengebari.watch")
EVERY_S = 60
Check = Callable[[], Awaitable[str]]  # "" when it is well, otherwise what is wrong


class Watch:
    """A trouble is told after it lasted `after` seconds, once, and again when it is over."""

    def __init__(self, tell: Callable[[str], Awaitable[object]], note: Callable[[str, str, str], object]):
        self.tell, self.note = tell, note
        self.checks: dict[str, tuple[Check, float]] = {}
        self.bad: dict[str, tuple[float, str, bool]] = {}  # since when, what, told
        self.looked = 0.0

    def add(self, name: str, check: Check, after: float = 0) -> None:
        self.checks[name] = (check, after)

    async def look(self) -> None:
        for name, (check, after) in self.checks.items():
            try:
                wrong = await asyncio.wait_for(check(), 25)
            except Exception as e:
                wrong = f"ما قدرتش أفحصه ({type(e).__name__})"
            since, _, told = self.bad.get(name, (time.time(), "", False))
            if wrong:
                if not told and time.time() - since >= after:
                    told = True
                    self.note("watch", f"مشكلة: {name}", wrong)
                    await self._say(f"⚠️ {name}: {wrong}")
                self.bad[name] = (since, wrong, told)
            elif name in self.bad:
                del self.bad[name]
                if told:
                    self.note("watch", f"رجع تمام: {name}", "")
                    await self._say(f"✅ {name}: رجع تمام.")
        self.looked = time.time()

    async def _say(self, text: str) -> None:
        try:
            await self.tell(text)
        except Exception as e:
            log.warning("could not tell the user: %s", type(e).__name__)

    def words(self) -> str:
        return "\n".join(f"{'⚠️' if n in self.bad else '✅'} {n}{': ' + self.bad[n][1] if n in self.bad else ''}" for n in self.checks)

    async def stay(self) -> None:
        while True:
            await self.look()
            await asyncio.sleep(EVERY_S)


def disk(folder: Path) -> Check:
    async def check() -> str:
        free = shutil.disk_usage(folder).free
        return f"المساحة على السيرفر قربت تخلص، فاضل {free / 1e9:.1f} جيجا" if free < 2e9 else ""
    return check


def page(url: str, what: str) -> Check:
    async def check() -> str:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.get(url)
        return f"{what} مش بيفتح (كود {r.status_code})" if r.status_code >= 500 else ""
    return check


def voice(key: Callable[[], str | None], spare: Callable[[], str | None] = lambda: None) -> Check:
    """The ElevenLabs credit, looked at once an hour. A key that may not see it is not a trouble."""
    last = [0.0, ""]

    async def check() -> str:
        if time.time() - float(last[0]) < 3600 or not (k := key()):
            return str(last[1])
        last[0] = time.time()
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.get("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": k})
        if r.status_code == 200:
            used, limit = r.json().get("character_count", 0), r.json().get("character_limit", 0)
            last[1] = f"رصيد ElevenLabs قرب يخلص (اتصرف {used * 100 // limit}%)، {'ولما يخلص المكالمات هتكمل بصوت جيميناي' if spare() else 'والمكالمات هتقف لما يخلص'}" if limit and used > limit * 0.9 else ""
        return str(last[1])
    return check
