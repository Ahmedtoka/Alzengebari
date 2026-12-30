"""Reports the owner set up on this computer: fixed commands that Claude can pick by name and nothing more."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

from .journal import clean

log = logging.getLogger("alzengebari.reports")
LIMIT, WAIT_S = 24000, 60


@dataclass(frozen=True)
class Report:
    about: str
    run: tuple[str, ...]


def load(cfg: dict[str, Any]) -> dict[str, Report]:
    return {n: Report(str(r["about"]), tuple(map(str, r["run"]))) for n, r in cfg.get("reports", {}).items()}


async def run(r: Report) -> str:
    """Its output. No shell and no words from Claude are involved."""
    p = await asyncio.create_subprocess_exec(*r.run, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                                             stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate(), WAIT_S)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        p.kill()
        await p.wait()
        raise
    if p.returncode:
        log.warning("a report failed: %s", clean(err.decode("utf-8", "replace"), 300))
        raise RuntimeError(f"it ended with {p.returncode}")
    text = out.decode("utf-8", "replace")
    return clean(text, LIMIT) + ("\n(cut: there is more)" if len(text) > LIMIT else "")
