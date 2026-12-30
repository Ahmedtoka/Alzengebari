"""Copies the log and memory to the dashboard, and brings back what the user changed there.

Requests are signed with a key only this side has; the dashboard's code holds the public half."""

from __future__ import annotations

import asyncio
import base64
import csv
import io
import json
import logging
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

from .journal import Journal

log = logging.getLogger("alzengebari.panel")
LINK_S = 600


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def load_key(path: Path) -> Ed25519PrivateKey:
    if not path.exists():
        with path.open("xb") as f:
            path.chmod(0o600)
            f.write(Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))
    return Ed25519PrivateKey.from_private_bytes(path.read_bytes())


def figures(folder: Path) -> list[dict[str, Any]]:
    """The last figures read from the live systems, as tables."""
    out = []
    for p in sorted(folder.glob("*.md")):
        head, about, table = (p.read_text("utf-8", "replace").split("\n\n", 2) + ["", ""])[:3]
        if " Table." not in head or not table.strip():
            continue
        rows = [r for r in csv.reader(io.StringIO(table.strip())) if r]
        out.append({"name": p.stem, "about": about[:400], "at": head.removeprefix("Read at ")[:16], "rows": [[c[:200] for c in r[:12]] for r in rows[:41]]})
    return out[:20]


class Panel:
    folder: Path | None = None  # where the last figures are
    _figures = ""

    def __init__(self, url: str, key: Ed25519PrivateKey, journal: Journal, status: Callable[[], dict[str, Any]],
                 command: Callable[[dict[str, Any]], None], transport: httpx.AsyncBaseTransport | None = None):
        self.url, self.key, self.journal, self.status, self.command = url.rstrip("/"), key, journal, status, command
        self.transport = transport

    @property
    def public(self) -> str:
        return base64.b64encode(self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()

    def link(self) -> str:
        """A sign-in link that works once, for ten minutes."""
        body = _b64(json.dumps({"for": "login", "exp": int(time.time()) + LINK_S, "id": secrets.token_hex(16)}).encode())
        return f"{self.url}/login?t={body}.{_b64(self.key.sign(b'login.' + body.encode()))}"

    async def sync(self, http: httpx.AsyncClient) -> bool:
        """One exchange. True if there is more to send."""
        j = self.journal
        rows = j.after(int(j.get("panel_sent", "0")))
        fresh = figures(self.folder) if self.folder else []
        new = bool(fresh) and json.dumps(fresh) != self._figures
        body = json.dumps({"log": rows, "facts": j.facts(), "reminders": j.reminders(), "tasks": j.tasks(),
                           "status": self.status(), "done": int(j.get("panel_command", "0")), **({"figures": fresh} if new else {})}, ensure_ascii=False).encode()
        ts = str(int(time.time()))
        sig = base64.b64encode(self.key.sign(f"sync.{ts}.".encode() + body)).decode()
        r = await http.post(f"{self.url}/api/sync", content=body, headers={"content-type": "application/json", "x-time": ts, "x-signature": sig})
        r.raise_for_status()
        got = r.json()
        if new:
            self._figures = json.dumps(fresh)
        if rows:
            j.set("panel_sent", str(rows[-1]["id"]))
        for c in got.get("commands", []):
            if int(c["id"]) <= int(j.get("panel_command", "0")):
                continue
            j.set("panel_command", str(int(c["id"])))  # before running it: never twice
            try:
                self.command(c)
            except Exception as e:
                log.warning("dashboard command failed: %s", type(e).__name__)
                j.add("error", "أمر من الداش بورد ما اتنفذش", str(e)[:200])
        return len(rows) == 100

    async def stay(self) -> None:
        async with httpx.AsyncClient(timeout=20, transport=self.transport) as http:
            wait = 4.0
            while True:
                try:
                    more = await self.sync(http)
                    wait = 0.2 if more else 4.0
                except Exception as e:
                    log.warning("dashboard not reachable: %s", type(e).__name__)
                    wait = min(max(wait, 4.0) * 2, 120)
                await asyncio.sleep(wait)
