"""Approval cards: one message to the phone, one answer tied to that message, no answer means no."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

# The Android app looks for exactly these three strings.
CARD = "🔐 محتاج موافقتك"
YES = "✅ موافق"
NO = "❌ لأ"
TIMEOUT_S = 600.0

Post = Callable[..., Awaitable[str]]


class Approvals:
    def __init__(self, post: Post, trusted: Callable[[str], Awaitable[bool]], timeout: float = TIMEOUT_S):
        self._post, self._trusted, self._timeout = post, trusted, timeout
        self._pending: dict[str, asyncio.Future[bool]] = {}
        self._early: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    @staticmethod
    def is_answer(msg: dict[str, Any]) -> bool:
        return msg["text"].strip() in (YES, NO)

    async def ask(self, title: str, detail: str, aloud: Callable[[], Awaitable[bool | None]] | None = None) -> bool:
        """`aloud` listens for the answer in a call: None means it was not given there, and the card stays open."""
        async with self._lock:  # one card at a time
            card = await self._post(f"{CARD}\n{title}\n\n{detail}")
            fut = asyncio.get_running_loop().create_future()
            self._pending[card] = fut
            ear = asyncio.create_task(self._listen(aloud, card, fut)) if aloud else None
            try:
                if early := self._early.pop(card, None):
                    await self.answer(early)
                return await asyncio.wait_for(fut, self._timeout)
            except asyncio.TimeoutError:
                await self._post("عدّى 10 دقايق من غير رد، فاعتبرتها لأ وما عملتش الخطوة دي.")
                return False
            finally:
                self._pending.pop(card, None)
                if ear and not fut.done():
                    ear.cancel()

    async def _listen(self, aloud: Callable[[], Awaitable[bool | None]], card: str, fut: asyncio.Future[bool]) -> None:
        said = await aloud()
        if said is not None and not fut.done():
            fut.set_result(said)
            await self._post(f"{YES if said else NO} بصوتك في المكالمة", card)

    async def answer(self, msg: dict[str, Any]) -> bool:
        """Takes the user's tap. False if no open card matches."""
        card = msg.get("reply_to")
        fut = self._pending.get(card) if card else None
        if fut is None:
            if card and self._lock.locked():  # the tap can beat our own POST's response
                self._early = {card: msg}
            return False
        yes = msg["text"].strip() == YES and await self._trusted(msg["msg_id"])
        if not fut.done():
            fut.set_result(yes)
        return True
