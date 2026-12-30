"""Recording a meeting over a call: keeps the sound, and hears when the user says it is over."""

from __future__ import annotations

import io
import re
import time
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

RATE = 16_000
PAUSE_S, MIN_S, LONGEST_S = 1.0, 1.5, 25.0  # a piece to check for the closing words ends at a pause
LOUD = 250  # speech, not room noise (RMS of 16-bit samples)
FLOOR_S, ABOVE = 30.0, 1.8  # how slowly the room's noise level is learned, and how far above it speech is

# «خلصنا الميتينج» at the end of a short sentence, so talking about another meeting does not stop this one.
_OVER = re.compile(r"(?:^|\s)(?:خلصنا|خلص|خلصت|انتهينا|انتهى|أنهينا|نهينا|قفلنا|اقفل|إقفل|اقفلي|انهي|أنهي|وقف)\s+(?:الـ*\s*|the\s+|el[\s-]+)?"
                   r"(?:ميت(?:ي)?نج|ميت(?:ي)?نغ|ميت(?:ي)?نق|ميتنج|اجتماع|إجتماع|تسجيل|meeting)"
                   r"(?:\s+(?:يا\s+\S+|خلاص|كده|شكرا|شكرًا|دلوقتي|بقى|بقي))*\s*$", re.I)


def is_over(said: str) -> bool:
    for sentence in re.split(r"[.!?؟،,\n]", said):
        if len(sentence.split()) <= 7 and _OVER.search(sentence.strip()):
            return True
    return False


def wav(pcm: bytes) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return out.getvalue()


def to_wav(raw: Path) -> Path:
    """The whole recording as a .wav file, a piece at a time."""
    p = raw.with_suffix(".wav")
    with raw.open("rb") as f, wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        while part := f.read(1 << 20):
            w.writeframes(part)
    return p


class Recorder:
    """Everything goes to disk at once, so a restart loses nothing."""

    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"{datetime.now():%Y-%m-%d %H-%M-%S}.pcm"
        self._f = self.path.open("ab")
        self.started = time.time()
        self.seconds = 0.0
        self.heard: list[str] = []  # the text of the pieces, in order
        self._piece = bytearray()
        self._quiet = 0.0
        self._floor = float(LOUD)
        self._spoke = False
        self._ready: list[bytes] = []

    def feed(self, pcm: bytes) -> None:
        if not pcm or self._f.closed:
            return
        self._f.write(pcm)
        self._f.flush()
        length = len(pcm) / 2 / RATE
        self.seconds += length
        self._piece += pcm
        a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        level = float(np.sqrt(np.mean(a * a)))
        # A fan or a café is steady: speech is what stands above the quietest moments of the last while.
        self._floor = level if level < self._floor else self._floor + (level - self._floor) * min(1.0, length / FLOOR_S)
        if level > max(LOUD, self._floor * ABOVE):
            self._spoke, self._quiet = True, 0.0
        else:
            self._quiet += length
        long = len(self._piece) / 2 / RATE
        if self._spoke and ((self._quiet >= PAUSE_S and long >= MIN_S) or long >= LONGEST_S):
            self._ready.append(bytes(self._piece))
            self._piece.clear()
            self._spoke, self._quiet = False, 0.0
        elif not self._spoke and long > 1:
            del self._piece[: -RATE]  # keep half a second of the silence before the next words

    def piece(self) -> bytes | None:
        return self._ready.pop(0) if self._ready else None

    def close(self) -> None:
        if self._piece and self._spoke:
            self._ready.append(bytes(self._piece))
            self._piece.clear()
        self._f.close()
