"""Questions to the user's live systems, read only: one SELECT at a time, run by the database client on the system's own server."""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
import shlex
import sys
import tomllib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from .journal import clean

log = logging.getLogger("alzengebari.systems")
ROWS, LIMIT, WAIT_S, QUERY_S = 400, 24000, 45, 20

_QUOTED = re.compile(r"'(?:[^'\\]|\\.|'')*'|\"(?:[^\"\\]|\\.|\"\")*\"|`[^`]*`", re.S)
_START = re.compile(r"\s*(select|with|show|describe|desc|explain)\b", re.I)
_NEVER = re.compile(r"\b(insert|update|delete|replace|drop|alter|create|truncate|grant|revoke|set|call|do|handler|lock|unlock|load_file|load|into|outfile|dumpfile"
                    r"|sleep|benchmark|get_lock|release_lock|prepare|execute|attach|detach|pragma|vacuum|reindex|begin|commit|rollback|start|kill|flush|reset"
                    r"|analyze|optimize|rename|install|shutdown|load_extension|writefile|readfile|edit|processlist|mysql|variables|grants)\b(?!\s*\()|"
                    r"\b(load_file|sleep|benchmark|get_lock|release_lock|load_extension|writefile|readfile|edit|sys_exec|sys_eval)\s*\(|:=|--|/\*|#", re.I)
_SECRET = re.compile(r"passw|passwd|remember_token|secret|api_?key|access_token|refresh_token|private_key|two_factor|otp|(^|[^a-z])(token|pin|pin_code|hash)([^a-z]|$)|_token\b", re.I)
# Every column at once would bring secret ones under other names; a * between two values is only a multiplication.
_EVERY = re.compile(r"(?:^|[.,(]|\b(?:select|all|distinct|distinctrow|straight_join|high_priority|sql_\w+))\s*\*", re.I)
_HASH = re.compile(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{40,}|\$argon2\S+")


@dataclass(frozen=True)
class System:
    about: str
    app: str  # the folder of its .env on the server
    kind: str = "mysql"


def load(p: Path) -> tuple[dict[str, System], tuple[str, ...]]:
    """The systems the owner wrote down on this computer, and the ssh command that reaches them."""
    if not p.is_file():
        return {}, ()
    cfg = tomllib.loads(p.read_text("utf-8"))
    return {n: System(str(s["about"]), str(s["app"]), str(s.get("kind", "mysql"))) for n, s in cfg["systems"].items()}, tuple(cfg["ssh"])


def check(sql: str, kind: str = "mysql") -> str:
    """The query on one line. Raises ValueError unless it is a single question that only reads."""
    # SQLite has no backslash escapes, and to it "x" and t.'x' can be column names.
    if '"' in sql or (kind != "mysql" and "\\" in sql) or re.search(r"\.\s*'", _QUOTED.sub(lambda m: "''" if m[0][0] == "'" else m[0], sql)):
        raise ValueError("write text in single quotes only" + (", without backslashes" if kind != "mysql" else ""))
    sql = sql.strip().rstrip(";").strip()
    if not sql or len(sql) > 6000 or "\0" in sql:
        raise ValueError("write one query of at most 6000 characters")
    bare = _QUOTED.sub(lambda m: " `x` " if m[0][0] == "`" else " 'x' ", sql)
    rest = bare.replace("'x'", "").replace("`x`", "")
    if not _START.match(sql) or ";" in bare or "\\" in rest or "'" in rest or '"' in rest or "`" in rest:
        raise ValueError("only one SELECT, SHOW, DESCRIBE or EXPLAIN is allowed")
    names = bare + " " + " ".join(q for q in _QUOTED.findall(sql) if q[0] == "`")
    if m := _NEVER.search(bare):
        raise ValueError(f"«{m[0].strip()}» is not allowed: this only reads")
    if m := _SECRET.search(re.sub(r"\s'x'\s", " ", names)):
        raise ValueError(f"«{m[0].strip()}» is off limits: passwords and keys are never read")
    if _EVERY.search(re.sub(r"\bcount\s*\(\s*\*\s*\)", "count(1)", bare, flags=re.I)):
        raise ValueError("name the columns you need instead of *: DESCRIBE the table to see them")
    # Line breaks outside quotes only separate words; inside quotes they would be sent as they are, so they are refused.
    if any("\n" in q or "\r" in q for q in _QUOTED.findall(sql)):
        raise ValueError("no line breaks inside text")
    return re.sub(r"\s*[\r\n]+\s*", " ", sql)


_MYSQL = r"""set -eu; cd ~/applications/%s; v(){ grep "^$1=" .env | head -1 | cut -d= -f2- | tr -d "\r" | sed "s/^\"//;s/\"$//;s/^'//;s/'$//"; }
exec mysql --defaults-extra-file=<(printf "[client]\nuser=\"%%s\"\npassword=\"%%s\"\nhost=\"%%s\"\n" "$(v DB_USERNAME)" "$(v DB_PASSWORD)" "$(v DB_HOST)") --sandbox --default-character-set=utf8mb4 --init-command="SET SESSION TRANSACTION READ ONLY" --connect-timeout=10 --batch --quick "$(v DB_DATABASE)" """
_SQLITE = r"""set -eu; cd ~/applications/%s; d=$(grep "^DB_DATABASE=" .env | head -1 | cut -d= -f2- | tr -d "\r\""); [ -n "$d" ] || d=database/database.sqlite
exec timeout %d php -r '$p=new PDO("sqlite:".$argv[1],null,null,[1000=>1]);$p->exec("PRAGMA query_only=1");$q=$p->query(stream_get_contents(STDIN));$f=fopen("php://stdout","w");$h=0;while($r=$q->fetch(PDO::FETCH_ASSOC)){if(!$h++)echo implode("\t",array_keys($r))."\n";echo implode("\t",array_map(fn($c)=>$c===null?"NULL":strtr((string)$c,["\t"=>" ","\n"=>"\\n"]),$r))."\n";if($h>%d)break;}' "$d" """


def remote(s: System) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", s.app) or ".." in s.app:
        raise ValueError("bad folder")
    return "bash -c " + shlex.quote(_MYSQL % s.app if s.kind == "mysql" else _SQLITE % (s.app, QUERY_S, ROWS))


def show(out: str) -> str:
    """Rows as CSV, without the columns that hold secrets."""
    lines = out.rstrip("\n").split("\n")
    if not lines or not lines[0]:
        return "No rows."
    head = lines[0].split("\t")
    hide = [bool(_SECRET.search(h)) for h in head]
    text = io.StringIO()
    w = csv.writer(text, lineterminator="\n")
    w.writerow(head)
    for line in lines[1:ROWS + 1]:
        w.writerow("[hidden]" if i < len(hide) and hide[i] else c for i, c in enumerate(line.split("\t")))
    t = _HASH.sub("[hidden]", clean(text.getvalue(), 10**9))
    more = len(lines) - 1 > ROWS or len(t) > LIMIT
    return t[:LIMIT] + ("\n(cut: there are more rows. Add up or filter in the query instead of reading them all.)" if more else "")


AGAIN_S = 4


async def ask(s: System, ssh: tuple[str, ...], sql: str) -> str:
    query = check(sql, s.kind)
    try:
        return await _once(s, ssh, query)
    except ConnectionError:  # the line, not the question: nothing was read
        log.info("a system was not reached; trying once more")
        await asyncio.sleep(AGAIN_S)
    try:
        return await _once(s, ssh, query)
    except ConnectionError as e:
        raise ValueError("the system could not be reached, twice. It is the connection, not the question: try again in a few minutes") from e


async def _once(s: System, ssh: tuple[str, ...], query: str) -> str:
    p = await asyncio.create_subprocess_exec(*ssh, remote(s), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(p.communicate((f"SET SESSION max_statement_time={QUERY_S};\n{query};\n" if s.kind == "mysql" else query).encode()), WAIT_S)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        p.kill()
        await p.wait()
        raise
    if p.returncode:
        why = clean(err.decode("utf-8", "replace"), 2000)
        found = re.search(r"(ERROR \d+.*|SQLSTATE.*)", why)
        log.warning("a question to a system failed: %s", why[-300:])
        if p.returncode == 255 and not found:  # ssh itself
            raise ConnectionError
        raise ValueError(found[0][:300] if found else "the system could not be reached")
    return show(out.decode("utf-8", "replace"))


if __name__ == "__main__":  # python -m alzengebari_runner.systems <system> "<query>"
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    known, how = load(Path.home() / ".alzengebari" / "systems.toml")
    try:
        print(f"read at {datetime.now():%Y-%m-%d %H:%M}\n" + asyncio.run(ask(known[sys.argv[1]], how, sys.argv[2])))
    except ValueError as e:
        sys.exit(f"refused: {e}")
