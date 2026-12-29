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

from .agent import Agent  # noqa: E402
from .approvals import CARD, Approvals  # noqa: E402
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


class Runner:
    def __init__(self, client: RelayClient, store: Store):
        self.client, self.store = client, store
        self.approvals = Approvals(self.post, self.trusted)
        self.agent: Runs | None = None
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
            self._spawn(self._decline(ev["call_id"]))

    async def _decline(self, call_id: str) -> None:
        try:
            await asyncio.to_thread(self.client.decline_call, call_id)
            await self.post("المكالمات الذكية لسه ما اتركّبتش. اكتبلي هنا وأنا أنفّذ.")
        except RelayError as e:
            log.warning("could not decline the call: %s", e)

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
        assert self.agent
        self.store.set_state("running", m["msg_id"])
        slow = asyncio.create_task(self._still_working())
        self.running = asyncio.create_task(self.agent.run(m["text"], self.store.get_state("session") or None))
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
        for part in split(answer):
            await self.post(part)
        self.store.set_state("running", "")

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


async def serve(roots: list[Path], model: str | None) -> None:
    s = load_settings()
    store = Store(HOME / "runner.db")
    with RelayClient(s.relay_url, s.api_key) as client:
        r = Runner(client, store)
        r.agent = Agent(Policy(roots), r.approvals, model)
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
        asyncio.run(serve([Path(f) for f in cfg["folders"]], cfg.get("model")))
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
