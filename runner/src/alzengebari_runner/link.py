"""The line between the assistant on the server and the user's laptop.

The laptop dials out over TLS with its own token. The server hands it work; the laptop runs it
with its own Claude, its own folders and its own rules, and asks for approvals through the server.

A dropped line does not end the work. The laptop goes on, asks again for an approval the drop cut short, and
keeps each answer until the server says it has it. After every reconnection both ends compare what is open."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import hmac
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from websockets.asyncio.client import connect
from websockets.asyncio.server import ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from . import files
from .mind import BRAND

log = logging.getLogger("alzengebari.link")
MAX_FRAME = 40 * 1024 * 1024
GRACE_S = 30 * 60  # how long work outlives a dropped line
RETRY_S = 15.0  # the longest wait between tries to reconnect


class Offline(Exception):
    pass


class Host(Protocol):
    """What the server's side does for a working laptop."""
    async def ask(self, title: str, detail: str) -> bool: ...
    async def take_file(self, name: str, data: bytes, note: str) -> None: ...
    def note(self, kind: str, title: str, detail: str) -> None: ...
    def read_outside(self) -> None: ...


class LaptopLine:
    """The server's end."""

    def __init__(self, host: Host, token: str, changed: Callable[[bool], None] = lambda up: None):
        if len(token) < 32:
            raise ValueError("the laptop token is too short")
        self.host, self._hash, self.changed = host, hashlib.sha256(token.encode()).digest(), changed
        self.ws: ServerConnection | None = None
        self.folders: list[str] = []
        self._waiting: dict[str, asyncio.Future[str]] = {}
        self._sent: dict[str, tuple[str, str]] = {}  # each open request, with the run of the laptop's program it was sent to
        self._boot = ""
        self._gone: asyncio.TimerHandle | None = None
        self._closing: set[asyncio.Task[Any]] = set()

    @property
    def online(self) -> bool:
        return self.ws is not None

    def _allowed(self, ws: ServerConnection, req: Any) -> Any:
        got = str(req.headers.get("Authorization", "")).removeprefix("Bearer ")
        if req.path != "/laptop" or not hmac.compare_digest(hashlib.sha256(got.encode()).digest(), self._hash):
            return ws.respond(404, "not found\n")
        return None

    async def listen(self, host: str, port: int) -> None:
        async with serve(self._serve, host, port, process_request=self._allowed, max_size=MAX_FRAME) as s:
            await s.serve_forever()

    async def _serve(self, ws: ServerConnection) -> None:
        replies: set[asyncio.Task[Any]] = set()
        try:
            async for raw in ws:
                m = json.loads(raw)
                t = m.get("type")
                if t == "hello":
                    self.folders = [str(f)[:200] for f in m.get("folders", [])][:50]
                    old, self.ws = self.ws, ws  # the newest connection is the live one: the old may be a dead socket
                    if old and old is not ws:
                        c = asyncio.create_task(old.close())
                        self._closing.add(c)
                        c.add_done_callback(self._closing.discard)
                    await self._compare(ws, str(m.get("boot", "")), {str(j) for j in m.get("jobs", [])})
                    self.changed(True)
                elif t == "done":
                    if (f := self._waiting.get(m.get("id"))) and not f.done():
                        if m.get("outside"):
                            self.host.read_outside()
                        f.set_result(str(m["answer"]))
                    await ws.send(json.dumps({"type": "got", "id": m.get("id")}))
                elif t == "note":
                    self.host.note(str(m["kind"])[:20], str(m["title"]), str(m.get("detail", "")))
                elif t == "say" and hasattr(self.host, "said"):
                    self.host.said(str(m["text"])[:20000])
                elif t == "mail" and hasattr(self.host, "mail"):
                    self.host.mail(m)
                elif t == "know" and hasattr(self.host, "know"):
                    self.host.know(str(m["name"]), str(m["text"])[:200_000])
                elif t in ("ask", "file"):
                    task = asyncio.create_task(self._reply(ws, m))
                    replies.add(task)
                    task.add_done_callback(replies.discard)
        finally:
            for task in replies:  # its open card can approve nothing any more
                task.cancel()
            if self.ws is ws:
                self.ws = None
                if self._gone:
                    self._gone.cancel()
                self._gone = asyncio.get_running_loop().call_later(GRACE_S, self._give_up)
                self.changed(False)

    def _give_up(self) -> None:
        if not self.ws:
            for f in self._waiting.values():
                if not f.done():
                    f.set_exception(Offline())

    async def _compare(self, ws: ServerConnection, boot: str, jobs: set[str]) -> None:
        """After a reconnection: what the laptop has, against what is still waited for here."""
        if self._gone:
            self._gone.cancel()
            self._gone = None
        self._boot = boot
        for rid, f in list(self._waiting.items()):
            if rid in jobs or f.done() or rid not in self._sent:
                continue
            to, raw = self._sent[rid]
            if boot and to == boot:  # the same program never got it: the line fell as it was sent
                await ws.send(raw)
            else:  # it was started again since, and the work ended with it: never run it twice
                f.set_exception(Offline())
        for rid in jobs - {r for r, f in self._waiting.items() if not f.done()}:
            await ws.send(json.dumps({"type": "stop", "id": rid}))  # stopped, or given up on, while the line was down

    async def _reply(self, ws: ServerConnection, m: dict[str, Any]) -> None:
        try:
            if m["type"] == "ask":
                ok = await self.host.ask(str(m["title"]), str(m["detail"]))
            else:
                await self.host.take_file(str(m["name"]), base64.b64decode(m["data"]), str(m.get("note", "")))
                ok = True
        except Exception as e:
            log.warning("%s for the laptop failed: %s", m["type"], type(e).__name__)
            ok = False
        try:
            await ws.send(json.dumps({"type": "answer", "id": m["id"], "ok": ok, "expired": not ok and getattr(self.host, "expired", False) is True}))
        except ConnectionClosed:
            log.warning("the laptop left before its answer")

    async def chat(self, name: str, data: bytes) -> None:
        """Puts a finished meeting into the user's Claude app, as a chat of its own."""
        if not self.ws:
            raise Offline
        try:
            await self.ws.send(json.dumps({"type": "chat", "name": name, "data": base64.b64encode(data).decode()}))
        except (OSError, ConnectionClosed) as e:
            raise Offline from e

    async def people(self, people: list[dict[str, Any]]) -> None:
        """Whose mail the laptop should look out for."""
        if self.ws:
            with contextlib.suppress(ConnectionClosed, OSError):  # sent again at the next connection
                await self.ws.send(json.dumps({"type": "people", "people": people}))

    async def backup(self, name: str, data: bytes) -> None:
        """A second copy of the assistant's memory, on the laptop."""
        if self.ws:
            await self.ws.send(json.dumps({"type": "backup", "name": name, "data": base64.b64encode(data).decode()}))

    async def run(self, text: str, sent: list[tuple[str, bytes]] | None = None) -> str:
        """Runs a request on the laptop. Raises Offline when it is away, or leaves midway and is not back in time."""
        if not self.ws:
            raise Offline
        rid = uuid.uuid4().hex
        raw = json.dumps({"type": "run", "id": rid, "text": text, "files": [
            {"name": n, "data": base64.b64encode(d).decode()} for n, d in sent or []]})
        fut = self._waiting[rid] = asyncio.get_running_loop().create_future()
        self._sent[rid] = (self._boot, raw)
        try:
            with contextlib.suppress(ConnectionClosed, OSError):  # sent again once the line is back
                await self.ws.send(raw)
            return await fut
        except asyncio.CancelledError:
            if self.ws:  # otherwise the laptop is told when it is back
                with contextlib.suppress(ConnectionClosed, OSError):
                    await self.ws.send(json.dumps({"type": "stop", "id": rid}))
            raise
        finally:
            self._waiting.pop(rid, None)
            self._sent.pop(rid, None)


class Laptop:
    """The laptop's end."""

    def __init__(self, url: str, token: str, folders: list[str], execute: Callable[[str], Awaitable[str]],
                 outside: Callable[[], bool] = lambda: False, inbox: Path | None = None):
        self.url, self.token, self.folders, self.execute, self.outside = url, token, folders, execute, outside
        self.ws: Any = None
        self.inbox = inbox
        self.backups: Path | None = None
        self.keep_chat: Callable[[str, bytes], Awaitable[None]] | None = None
        self.on_people: Callable[[list[dict[str, Any]]], None] | None = None
        self._chats: set[asyncio.Task[Any]] = set()
        self._waiting: dict[str, asyncio.Future[bool]] = {}
        self._jobs: dict[str, asyncio.Task[Any]] = {}
        self.expired = False  # the last approval asked for ran out of time
        self.boot = uuid.uuid4().hex  # this run of the program
        self._seen: set[str] = set()  # a request sent twice is run once
        self._outbox: dict[str, str] = {}  # answers the server has not said it has
        self._up = asyncio.Event()
        self._gone: asyncio.TimerHandle | None = None

    async def _call(self, m: dict[str, Any]) -> bool:
        """Asked again after a dropped line: a yes counts only once its answer has arrived."""
        until = time.monotonic() + GRACE_S
        while True:
            try:
                await asyncio.wait_for(self._up.wait(), max(0.0, until - time.monotonic()))
            except asyncio.TimeoutError:
                return False
            rid = uuid.uuid4().hex
            fut = self._waiting[rid] = asyncio.get_running_loop().create_future()
            try:
                await self.ws.send(json.dumps({**m, "id": rid}))
                return await fut
            except (OSError, ConnectionClosed, AttributeError):  # AttributeError: it fell just now
                await asyncio.sleep(0.2)
            finally:
                self._waiting.pop(rid, None)

    async def ask(self, title: str, detail: str) -> bool:
        return await self._call({"type": "ask", "title": title, "detail": detail})

    async def say(self, text: str) -> None:
        """A message for the user that answers no request."""
        await self._pass({"type": "say", "text": text})

    async def mail(self, m: dict[str, str]) -> None:
        """A message from someone the user wants to hear of at once."""
        await self._pass({**m, "type": "mail"})

    async def _pass(self, m: dict[str, Any]) -> None:
        """Waits for the line if it is down."""
        while True:
            try:
                if self.ws:
                    await self.ws.send(json.dumps(m))
                    return
            except (OSError, ConnectionClosed):
                pass
            await asyncio.sleep(5)

    async def know(self, name: str, text: str) -> bool:
        try:
            if self.ws:
                await self.ws.send(json.dumps({"type": "know", "name": name, "text": text}))
                return True
        except (OSError, ConnectionClosed):
            pass
        return False

    async def send_file(self, path: Path, note: str) -> None:
        data = base64.b64encode(await asyncio.to_thread(path.read_bytes)).decode()
        if not await self._call({"type": "file", "name": path.name, "data": data, "note": note}):
            raise RuntimeError("the server could not pass it on")

    def note(self, kind: str, title: str, detail: str = "") -> None:
        if self.ws:
            t = asyncio.ensure_future(self.ws.send(json.dumps({"type": "note", "kind": kind, "title": title, "detail": detail})))
            t.add_done_callback(lambda t: t.cancelled() or t.exception())

    async def _run(self, rid: str, text: str, sent: list[dict[str, str]]) -> None:
        try:
            if sent and self.inbox:
                paths = [str(await asyncio.to_thread(files.save, self.inbox, str(f["name"]), base64.b64decode(f["data"]))) for f in sent]
                text = files.request(text, ["Files the user shared, saved here:\n" + "\n".join(paths)])
            answer = await self.execute(text)
        except Exception as e:
            log.exception("work failed")
            answer = f"حصلت مشكلة على اللاب توب وما كملتش ({type(e).__name__})."
        self._outbox[rid] = json.dumps({"type": "done", "id": rid, "answer": answer, "outside": self.outside() or text.startswith(BRAND)})
        try:
            if self.ws:
                await self.ws.send(self._outbox[rid])
        except (OSError, ConnectionClosed):
            log.warning("the answer waits for the line")

    def _drop_jobs(self) -> None:
        for t in list(self._jobs.values()):
            t.cancel()

    def _backup(self, name: str, data: bytes) -> None:
        assert self.backups
        try:
            self.backups.mkdir(parents=True, exist_ok=True)
            (self.backups / files.safe_name(name)).write_bytes(data)
            for old in sorted(self.backups.glob("memory-*.db.gz"))[:-30]:
                old.unlink()
        except OSError:
            log.exception("the memory's copy could not be kept")

    async def _chat(self, name: str, data: bytes) -> None:
        assert self.keep_chat
        try:
            await self.keep_chat(name, data)
        except Exception:
            log.exception("a meeting could not be put in the Claude app")

    async def stay(self) -> None:
        """Keeps the line up for as long as the laptop is on."""
        wait = 2.0
        while True:
            try:
                async with connect(self.url, additional_headers={"Authorization": f"Bearer {self.token}"}, max_size=MAX_FRAME) as ws:
                    wait = 2.0
                    log.info("connected to the assistant")
                    if self._gone:
                        self._gone.cancel()
                        self._gone = None
                    await ws.send(json.dumps({"type": "hello", "folders": self.folders, "boot": self.boot, "jobs": [*self._jobs, *self._outbox]}))
                    for raw in list(self._outbox.values()):
                        await ws.send(raw)
                    self.ws = ws
                    self._up.set()
                    async for raw in ws:
                        m = json.loads(raw)
                        if m["type"] == "run":
                            if m["id"] not in self._seen:
                                self._seen.add(m["id"])
                                t = self._jobs[m["id"]] = asyncio.create_task(self._run(m["id"], str(m["text"]), m.get("files") or []))
                                t.add_done_callback(lambda _, i=m["id"]: self._jobs.pop(i, None))
                        elif m["type"] == "got":
                            self._outbox.pop(m["id"], None)
                        elif m["type"] == "chat" and self.keep_chat:
                            c = asyncio.create_task(self._chat(str(m["name"]), base64.b64decode(m["data"])))
                            self._chats.add(c)
                            c.add_done_callback(self._chats.discard)
                        elif m["type"] == "people" and self.on_people:
                            self.on_people(m["people"])
                        elif m["type"] == "backup" and self.backups:
                            await asyncio.to_thread(self._backup, str(m["name"]), base64.b64decode(m["data"]))
                        elif m["type"] == "stop":
                            self._outbox.pop(m["id"], None)
                            if m["id"] in self._jobs:
                                self._jobs[m["id"]].cancel()
                        elif m["type"] == "answer" and (f := self._waiting.get(m["id"])) and not f.done():
                            self.expired = m.get("expired") is True
                            f.set_result(m["ok"] is True)
            except asyncio.CancelledError:  # the program is ending
                self._drop_jobs()
                raise
            except Exception as e:
                log.warning("no line to the assistant: %s", type(e).__name__)
            finally:
                self.ws = None
                self._up.clear()
                for f in self._waiting.values():  # asked again once the line is back
                    if not f.done():
                        f.set_exception(ConnectionResetError())
                if self._jobs and not self._gone:  # the server gives up at about the same time
                    self._gone = asyncio.get_running_loop().call_later(GRACE_S, self._drop_jobs)
            await asyncio.sleep(wait)
            wait = min(wait * 2, RETRY_S)
