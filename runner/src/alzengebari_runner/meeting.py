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


_NAME = r"(?:ال)?(?:زنج|زنك|زكج|زنغ|زنق)\w*|z[aei]n?[gjy]\w*|zyng\w*|zanz\w*"
_CLOSE = r"(?:[ونه]*ن?[أإا]?قفل(?:ي|ها|ه|وا)?|infla|[إا]?نفل|نهي|[أإا]نهي|خلصنا|خلاص)"
# «اقفل يا زنجباري», also as it gets misheard. Looser than `is_over`, as it is only asked about.
_ASKS = re.compile(rf"(?<!\w){_CLOSE}(?!\w)(?:\W+\w+){{0,4}}?\W+(?:{_NAME})(?!\w)|(?<!\w)(?:{_NAME})\W+(?:\w+\W+){{0,2}}?{_CLOSE}(?!\w)", re.I)
_ENDED = re.compile(r"(?<!\w)(?:إحنا |احنا |كده )*خلصنا\s+(?:الـ*\s*|the\s+)?(?:ميت\w*نج|اجتماع|تسجيل|meeting)\b.{0,40}\bنقفل", re.I)
_YES = re.compile(r"(?<!\w)(?:آه|اه|أه|أيوه|ايوه|أيوة|ايوة|أيوا|ايوا|أكيد|اكيد|تمام|متأكد|متاكد|اقفل|إقفل|أقفل|اقفلي|yes|yeah|ok|okay|أوكيه|اوكيه|اوكي)(?!\w)", re.I)
_NO = re.compile(r"(?<!\w)(?:لأ|لا|لسه|لسة|استنى|استني|مش|كمل|كمّل|سيب|no|wait)(?!\w)|ما\s*تقفل", re.I)
_OURS = re.compile(r"مت[أا]كد\w*\W+(?:\w+\W+){0,2}?(?:عايز|عاوز)\w*(?:\W+(?:[إا]ني\W+)?\w+)?")  # our own question, heard back from the phone's speaker


def may_be_over(said: str) -> bool:
    said = _OURS.sub(" ", said)
    return bool(_ASKS.search(said) or _ENDED.search(said))


def closes(said: str) -> bool | None:
    """Their answer to whether the meeting should be closed. None: it was not an answer."""
    said = _OURS.sub(" ", said)
    if len(said.split()) > 12:
        return None
    return False if _NO.search(said) else True if _YES.search(said) else None


def tones() -> bytes:
    """Two short beeps, at the voices' 24 kHz."""
    t = np.arange(int(24_000 * 0.18)) / 24_000
    beep = lambda f: np.round(np.sin(2 * np.pi * f * t) * np.minimum(1, np.minimum(t, t[::-1]) * 100) * 9000).astype(np.int16).tobytes()  # noqa: E731
    return beep(660) + bytes(4800) + beep(880)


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
        self._ready: list[tuple[bytes, float]] = []
        self.at = 0.0  # where in the recording the piece last taken ended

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
            self._ready.append((bytes(self._piece), self.seconds))
            self._piece.clear()
            self._spoke, self._quiet = False, 0.0
        elif not self._spoke and long > 1:
            del self._piece[: -RATE]  # keep half a second of the silence before the next words

    def piece(self) -> bytes | None:
        if not self._ready:
            return None
        pcm, self.at = self._ready.pop(0)
        return pcm

    def close(self) -> None:
        if self._piece and self._spoke:
            self._ready.append((bytes(self._piece), self.seconds))
            self._piece.clear()
        self._f.close()
