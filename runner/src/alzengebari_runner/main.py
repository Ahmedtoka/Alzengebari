"""Listens for the user's messages and runs them one at a time."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
import tomllib
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Protocol

HOME = Path(os.environ.setdefault("AGENTRING_HOME", str(Path.home() / ".alzengebari")))

from agentring.config import load_settings  # noqa: E402
from agentring.relay_client import RelayClient, RelayError  # noqa: E402
from agentring.store import Store  # noqa: E402
from agentring.sync import FatalSyncError, catch_up, run_ws  # noqa: E402

from . import files  # noqa: E402
from .agent import Agent  # noqa: E402
from .approvals import CARD, Approvals  # noqa: E402
from .phone import Phone  # noqa: E402
from .policy import Policy  # noqa: E402

log = logging.getLogger("alzengebari")
STOP = {"وقف", "اقف", "stop"}
RESET = {"ابدأ من جديد", "محادثة جديدة", "reset"}
CHUNK = 3800
SLOW_S = 45.0


class Runs(Protocol):
    async def run(self, text: str, resume: str | None) -> tuple[str, str | None]: ...


def split(text: str) -> list[str]:
    """Fits an answer into messages, cutting at line ends. It can never look like an approval card."""
    text = text.strip().replace(CARD, CARD[1:].strip()) or "خلصت."
    out = []
    while len(text) > CHUNK:
        cut = text.rfind("\n", CHUNK // 2, CHUNK)
        cut = cut if cut > 0 else CHUNK
        out.append(text[:cut])
        text = text[cut:].strip()
    return [*out, text] if text else out


class Assistant:
    """Offers `call_me` only while the voice key is there."""

    def __init__(self, policy: Policy, runner: Runner, model: str | None):
        self.agent, self.runner = Agent(policy, runner.approvals, model, send=runner.send_file), runner

    async def run(self, text: str, resume: str | None) -> tuple[str, str | None]:
        phone = self.runner.phone
        self.agent.ring = self.runner.ring if phone and phone.ready else None
        return await self.agent.run(text, resume)


class Runner:
    def __init__(self, client: RelayClient, store: Store):
        self.client, self.store = client, store
        self.approvals = Approvals(self.post, self.trusted)
        self.agent: Runs | None = None
        self.phone: Phone | None = None
        self.inbox: Path | None = None
        self._one = asyncio.Lock()  # one request at a time, typed or spoken
        self.jobs: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.running: asyncio.Task[Any] | None = None
        self._tasks: set[asyncio.Task[Any]] = set()

    async def post(self, text: str) -> str:
        for wait in (1, 3, 9, 0):
            try:
                return (await asyncio.to_thread(self.client.post_message, text))["msg_id"]
            except RelayError as e:
                if not wait or 400 <= e.status < 500 and e.status != 429:
                    raise
                await asyncio.sleep(wait)
        raise AssertionError

    async def trusted(self, msg_id: str) -> bool:
        """The phone that sent it is still paired. When in doubt, no."""
        try:
            m = await asyncio.to_thread(self.client.get_message, msg_id)
            devices = await asyncio.to_thread(self.client.list_devices)
        except RelayError as e:
            log.warning("cannot check the sender: %s", e)
            return False
        return m.get("from") == "user" and m.get("device_id") in {d["device_id"] for d in devices}

    def _spawn(self, coro: Any) -> None:
        t = asyncio.create_task(coro)
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    def on_event(self, ev: dict[str, Any]) -> None:
        if ev.get("type") == "msg.new" and ev.get("from") == "user":
            self.take_new()
        elif ev.get("type") == "call.invite" and ev.get("direction") == "user_to_agent":
            if self.phone:
                self._spawn(self.phone.answer(ev))

    def ring(self, reason: str) -> bool:
        if not self.phone or self.phone.busy:
            return False
        self._spawn(self.phone.call(reason))
        return True

    def take_new(self) -> None:
        """Marks messages as taken before running them, so a crash never repeats an action."""
        for m in self.store.replies(undelivered_only=True):
            self.store.mark_delivered([m["msg_id"]], int(time.time() * 1000))
            text = m["text"].strip()
            if self.approvals.is_answer(m):
                self._spawn(self._answer(m))
            elif text in STOP:
                self._spawn(self._stop(m))
            else:
                self.jobs.put_nowait(m)

    async def _answer(self, m: dict[str, Any]) -> None:
        if not await self.approvals.answer(m) and m.get("reply_to") not in self.approvals._early:
            await self.post("الموافقة دي وقتها خلص، وما عملتش حاجة بيها.")

    async def _stop(self, m: dict[str, Any]) -> None:
        if not await self.trusted(m["msg_id"]):
            return
        while not self.jobs.empty():
            self.jobs.get_nowait()
        if self.running and not self.running.done():
            self.running.cancel()
        else:
            await self.post("مفيش حاجة شغالة دلوقتي.")

    async def _still_working(self) -> None:
        await asyncio.sleep(SLOW_S)
        await self.post("لسه شغال على طلبك. لو عايزني أقف ابعت: وقف")

    async def handle(self, m: dict[str, Any]) -> None:
        if not await self.trusted(m["msg_id"]):
            log.warning("ignored a message from a phone that is not paired")
            return
        if m["text"].strip() in RESET:
            self.store.set_state("session", "")
            await self.post("تمام، بدأنا من جديد.")
            return
        try:
            text = await self.open_shared(m["text"])
        except (RelayError, OSError, ValueError) as e:
            log.warning("could not take a shared file: %s", type(e).__name__)
            await self.post("ما قدرتش أستلم اللي شاركته. ابعته تاني.")
            return
        await self.reply(await self.execute(text, m["msg_id"]))
        self.store.set_state("running", "")

    async def open_shared(self, text: str) -> str:
        """Saves shared files, writes out voice notes, and marks it all as data."""
        got, words, shared_text = files.parse(text)
        parts = []
        for file_id, name in got:
            if self.inbox is None:
                raise ValueError("no inbox")
            data = await asyncio.to_thread(self.client.download_file, file_id)
            p = await asyncio.to_thread(files.save, self.inbox, name, data)
            parts.append(f"File: {p}")
            if p.suffix.lower() in files.AUDIO:
                key = self.phone.key() if self.phone else None
                try:
                    if not key:
                        raise RuntimeError("no ElevenLabs key")
                    parts.append("What is said in it: " + await asyncio.to_thread(files.transcribe, key, name, data))
                except Exception as e:
                    log.warning("could not transcribe: %s", e)
                    parts.append("(This voice recording could not be written out. Tell the user.)")
        return files.request(words, [*parts, *([shared_text] if shared_text else [])])

    async def send_file(self, path: Path, note: str) -> None:
        if path.stat().st_size > files.MAX_BYTES:
            raise ValueError("larger than 25 MB")
        up = await asyncio.to_thread(lambda: self.client.upload_file(path.name, path.read_bytes()))
        await self.post(f"📎 {up['file_id']} {up['name']}\n{note.strip()[:1000]}".strip())

    async def reply(self, answer: str) -> str:
        last = ""
        for part in split(answer):
            last = await self.post(part)
        return last

    async def execute(self, text: str, tag: str = "call") -> str:
        async with self._one:
            return await self._execute(text, tag)

    async def _execute(self, text: str, tag: str) -> str:
        assert self.agent
        self.store.set_state("running", tag)
        slow = asyncio.create_task(self._still_working())
        self.running = asyncio.create_task(self.agent.run(text, self.store.get_state("session") or None))
        try:
            answer, session = await self.running
            self.store.set_state("session", session or "")
        except asyncio.CancelledError:
            if not self.running.cancelled():  # we are shutting down, not the user's stop
                self.running.cancel()
                raise
            answer = "وقفت. اللي اتعمل قبل ما توقفني فضل زي ما هو."
        except Exception as e:
            log.exception("request failed")
            self.store.set_state("session", "")
            answer = f"حصلت مشكلة وما كملتش الطلب ({type(e).__name__}). جرّب تاني."
        finally:
            slow.cancel()
        return answer

    async def work(self) -> None:
        while True:
            m = await self.jobs.get()
            try:
                await self.handle(m)
            except RelayError as e:
                log.error("could not send the answer: %s", e)

    async def start(self) -> None:
        first = self.store.get_state("ready") is None
        await asyncio.to_thread(catch_up, self.client, self.store)
        if first:  # messages from before the runner existed are not requests
            while old := self.store.replies(undelivered_only=True):
                self.store.mark_delivered([m["msg_id"] for m in old], int(time.time() * 1000))
            self.store.set_state("ready", "1")
        if self.store.get_state("running"):
            self.store.set_state("running", "")
            await self.post("الجهاز أو البرنامج وقف وأنا شغال على آخر طلب، فما كملتوش. ابعته تاني لو لسه عايزه.")
        self.take_new()


async def serve(cfg: dict[str, Any]) -> None:
    s = load_settings()
    store = Store(HOME / "runner.db")
    with RelayClient(s.relay_url, s.api_key) as client:
        r = Runner(client, store)
        r.inbox = Path(cfg["folders"][0]) / "Inbox"

        async def spoken(text: str) -> str:
            answer = await r.execute(text)
            store.set_state("running", "")
            return answer
        r.phone = Phone(client, r.reply, spoken, voice=cfg.get("elevenlabs_voice_id"), state_file=HOME / "elevenlabs.json",
                        key_file=Path(cfg.get("elevenlabs_key_file") or HOME / "elevenlabs.txt"))
        r.agent = Assistant(Policy([Path(f) for f in cfg["folders"]]), r, cfg.get("model"))
        while True:
            try:
                await r.start()
                break
            except RelayError as e:
                if e.status == 401:
                    raise
                log.warning("relay not reachable yet: %s", e)
                await asyncio.sleep(15)
        worker = asyncio.create_task(r.work())
        listener = asyncio.create_task(run_ws(client, s.api_key, store, r.on_event))
        done, rest = await asyncio.wait({worker, listener}, return_when=asyncio.FIRST_COMPLETED)
        for t in rest:
            t.cancel()
        for t in done:
            t.result()


def main() -> None:
    HOME.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(HOME / "runner.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, handlers=[handler], format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    cfg = tomllib.loads((HOME / "runner.toml").read_text(encoding="utf-8"))
    os.environ.pop("AGENTRING_API_KEY", None)  # never inherited by commands Claude runs
    try:
        asyncio.run(serve(cfg))
    except (FatalSyncError, RelayError) as e:
        log.error("stopped: %s", e)
        sys.exit(1)
    except KeyboardInterrupt:
        pass
    except Exception:
        log.exception("stopped")
        raise


if __name__ == "__main__":
    main()
