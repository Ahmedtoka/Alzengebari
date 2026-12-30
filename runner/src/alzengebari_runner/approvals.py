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
        self.expired = False  # the last card closed without an answer

    @staticmethod
    def is_answer(msg: dict[str, Any]) -> bool:
        return msg["text"].strip() in (YES, NO)

    async def ask(self, title: str, detail: str, aloud: Callable[[], Awaitable[bool | None]] | None = None) -> bool:
        """`aloud` asks in the call first; a card is sent only if that gives no answer (None)."""
        async with self._lock:  # one card at a time
            self.expired = False
            if aloud and (said := await aloud()) is not None:
                return said
            card = await self._post(f"{CARD}\n{title}\n\n{detail}")
            fut = asyncio.get_running_loop().create_future()
            self._pending[card] = fut
            try:
                if early := self._early.pop(card, None):
                    await self.answer(early)
                return await asyncio.wait_for(fut, self._timeout)
            except asyncio.TimeoutError:
                self.expired = True
                await self._post("استنيت موافقتك 10 دقايق وما جاش رد، فقفلت الكارت وما عملتش الخطوة دي. لو لسه عايزها اطلبها تاني.")
                return False
            finally:
                self._pending.pop(card, None)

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
