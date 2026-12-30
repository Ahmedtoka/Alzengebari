"""What the assistant remembers: a log of everything that happened, lasting facts, reminders
and work waiting for the laptop. One SQLite file; the dashboard gets a copy."""

from __future__ import annotations

import contextlib
import gzip
import re
import shutil
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

MAX_FACTS = 200
LATE_S = 2 * 3600
REPEATS = {"": None, "daily": timedelta(days=1), "weekly": timedelta(days=7)}
_KEYS = re.compile(r"\b(?:sk|ak|at|pt|xi|ghp|gho|xox[a-z])[-_][A-Za-z0-9_\-]{16,}|\bgithub_pat_\w{20,}|\bAIza[\w\-]{30,}"
                   r"|\beyJ[\w\-]{10,}\.[\w\-]{10,}\.[\w\-]{5,}|-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END[^\n]*|$)")

SCHEMA = """
CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, kind TEXT NOT NULL,
  title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS log_ts ON log (ts);
CREATE TABLE IF NOT EXISTS facts (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL UNIQUE, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, due INTEGER NOT NULL, how TEXT NOT NULL,
  text TEXT NOT NULL, repeat TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'waiting');
CREATE TABLE IF NOT EXISTS tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, created INTEGER NOT NULL, text TEXT NOT NULL,
  state TEXT NOT NULL DEFAULT 'waiting');
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


# "password: xyz", "الباسورد هو xyz", DB_PASSWORD=xyz and user:pass@host, but not talk about passwords.
_SAID = re.compile(r"(?i)(\b[\w.-]*(?:password|passwd|pwd|passcode|secret|api[_-]?key|access[_-]?token|auth[_-]?token)\b[\"'`]?\s*(?:is\s+|[:=]+>?\s*)[\"'`]*"
                   r"|(?:ال)?(?:باسورد|باسوورد|كلمة السر|كلمة المرور|الرقم السري)\s*(?:هو|هي|بتاعه|بتاعها)?\s*[:=]?\s*[\"'`]*(?=[\x21-\x7e]{5,}))"
                   r"(?!null\b|none\b|true\b|false\b|required|string|\$|env\(|config\(|\*\*|<|\[|\()([\x21-\x7e]{4,}?)(?=[\"'`,;)\s]|$)")
_URL_PASS = re.compile(r"(\b[a-z][a-z0-9+.-]*://[^\s:/@]+:)[^\s@/]+(?=@)", re.I)


def clean(text: str, limit: int = 8000) -> str:
    """Keys, tokens and written-out passwords never reach the log or an answer, whoever wrote them."""
    text = _KEYS.sub("[سر محذوف]", text)
    return _URL_PASS.sub(r"\1[سر محذوف]", _SAID.sub(r"\1[سر محذوف]", text))[:limit]


class Journal:
    def __init__(self, path: Path | str):
        self.path = path
        self.db = sqlite3.connect(path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    # log
    def add(self, kind: str, title: str, detail: str = "") -> int:
        cur = self.db.execute("INSERT INTO log (ts, kind, title, detail) VALUES (?, ?, ?, ?)",
                              (int(time.time() * 1000), kind, clean(title, 300), clean(detail)))
        return int(cur.lastrowid or 0)

    def after(self, log_id: int, limit: int = 100) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM log WHERE id > ? ORDER BY id LIMIT ?", (log_id, limit))]

    def search(self, words: str = "", start: str = "", end: str = "", limit: int = 30) -> list[dict[str, Any]]:
        """Newest first; every word must appear. Days are local, YYYY-MM-DD, both included."""
        q, args = "SELECT * FROM log WHERE 1", []
        for w in words.split()[:8]:
            q += " AND (title LIKE ? ESCAPE '\\' OR detail LIKE ? ESCAPE '\\')"
            like = "%" + re.sub(r"([\\%_])", r"\\\1", w) + "%"
            args += [like, like]
        if start:
            q += " AND ts >= ?"
            args.append(int(datetime.fromisoformat(start[:10]).timestamp() * 1000))
        if end:
            q += " AND ts < ?"
            args.append(int((datetime.fromisoformat(end[:10]) + timedelta(days=1)).timestamp() * 1000))
        return [dict(r) for r in self.db.execute(q + " ORDER BY id DESC LIMIT ?", [*args, max(1, min(limit, 100))])]

    # facts
    def facts(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM facts ORDER BY id")]

    def remember(self, text: str) -> int:
        text = clean(" ".join(text.split()), 500)
        if not text:
            raise ValueError("nothing to remember")
        if len(self.facts()) >= MAX_FACTS:
            raise ValueError(f"memory is full ({MAX_FACTS} facts); forget something first")
        self.db.execute("INSERT OR IGNORE INTO facts (text, created) VALUES (?, ?)", (text, int(time.time() * 1000)))
        self.add("memory", "حفظ معلومة", text)
        return int(self.db.execute("SELECT id FROM facts WHERE text = ?", (text,)).fetchone()[0])

    def forget(self, fact_id: int) -> bool:
        row = self.db.execute("SELECT text FROM facts WHERE id = ?", (fact_id,)).fetchone()
        if row:
            self.db.execute("DELETE FROM facts WHERE id = ?", (fact_id,))
            self.add("memory", "مسح معلومة", row["text"])
        return row is not None

    # reminders
    def remind(self, at: str, text: str, how: str = "message", repeat: str = "") -> dict[str, Any]:
        due = datetime.fromisoformat(at)
        if how not in ("message", "call", "task") or repeat not in REPEATS or not text.strip():
            raise ValueError("how is message, call or task; repeat is empty, daily or weekly")
        if due.timestamp() < time.time() - 60:
            raise ValueError("that time has passed")
        cur = self.db.execute("INSERT INTO reminders (due, how, text, repeat) VALUES (?, ?, ?, ?)",
                              (int(due.timestamp()), how, clean(text, 2000), repeat))
        self.add("reminder", f"ميعاد جديد {due:%Y-%m-%d %H:%M}", text)
        return {"id": cur.lastrowid, "at": f"{due:%Y-%m-%d %H:%M}"}

    def reminders(self) -> list[dict[str, Any]]:
        return [{**dict(r), "at": f"{datetime.fromtimestamp(r['due']):%Y-%m-%d %H:%M}"}
                for r in self.db.execute("SELECT * FROM reminders WHERE state = 'waiting' ORDER BY due")]

    def cancel_reminder(self, rid: int) -> bool:
        ok = self.db.execute("UPDATE reminders SET state = 'cancelled' WHERE id = ? AND state = 'waiting'", (rid,)).rowcount == 1
        if ok:
            self.add("reminder", "إلغاء ميعاد", str(rid))
        return ok

    def take_due(self, now: float | None = None) -> list[dict[str, Any]]:
        """Due reminders, each handed out once. `late` marks one missed by hours while we were off."""
        now = time.time() if now is None else now
        out = []
        for r in self.db.execute("SELECT * FROM reminders WHERE state = 'waiting' AND due <= ? ORDER BY due", (now,)).fetchall():
            step = REPEATS[r["repeat"]]
            if step:
                nxt = datetime.fromtimestamp(r["due"])
                while nxt.timestamp() <= now:
                    nxt += step
                self.db.execute("UPDATE reminders SET due = ? WHERE id = ?", (int(nxt.timestamp()), r["id"]))
            else:
                self.db.execute("UPDATE reminders SET state = 'done' WHERE id = ?", (r["id"],))
            out.append({**dict(r), "late": now - r["due"] > LATE_S})
        return out

    def put_back(self, r: dict[str, Any]) -> None:
        """A reminder that could not be delivered waits at its own time again, repeating ones too."""
        self.db.execute("UPDATE reminders SET state = 'waiting', due = ? WHERE id = ? AND state != 'cancelled'", (r["due"], r["id"]))

    # work waiting for the laptop
    def add_task(self, text: str) -> int:
        cur = self.db.execute("INSERT INTO tasks (created, text) VALUES (?, ?)", (int(time.time() * 1000), clean(text)))
        return int(cur.lastrowid or 0)

    def tasks(self, state: str = "waiting") -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM tasks WHERE state = ? ORDER BY id", (state,))]

    def set_task(self, tid: int, state: str) -> None:
        self.db.execute("UPDATE tasks SET state = ? WHERE id = ?", (state, tid))

    # settings
    def get(self, key: str, default: str = "") -> str:
        r = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return r["value"] if r else default

    def set(self, key: str, value: str) -> None:
        self.db.execute("INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    def about_user(self) -> str:
        """The facts, as notes for a prompt."""
        return "\n".join(f"- ({f['id']}) {f['text']}" for f in self.facts()) or "- (nothing saved yet)"

    def copy_to(self, p: Path) -> None:
        """A whole copy, taken safely while the log is in use."""
        p.parent.mkdir(parents=True, exist_ok=True)
        plain = p.with_suffix("")
        with contextlib.closing(sqlite3.connect(self.path)) as src, contextlib.closing(sqlite3.connect(plain)) as out:
            src.backup(out)
        with plain.open("rb") as f, gzip.open(p, "wb") as z:
            shutil.copyfileobj(f, z)
        plain.unlink()
        p.chmod(0o600)

    def day(self, date: datetime | None = None) -> str:
        """One day's log as plain lines, for a report."""
        d = f"{date or datetime.now():%Y-%m-%d}"
        rows = reversed(self.search(start=d, end=d, limit=100))
        return "\n".join(f"{datetime.fromtimestamp(r['ts'] / 1000):%H:%M} [{r['kind']}] {r['title']}: {r['detail'][:300]}" for r in rows)
