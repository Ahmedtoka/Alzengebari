import asyncio
import json
import time
from types import SimpleNamespace

import pytest

from alzengebari_runner import chats, sheets, systems
from alzengebari_runner.desk import Desk
from alzengebari_runner.journal import Journal, clean
from alzengebari_runner.keep import Keeper
from alzengebari_runner.policy import Policy
from alzengebari_runner.watch import Watch

from test_runner import make, until


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM orders WHERE status = 'delete; me' AND d >= '2026-12-01'", "with x as (select 1 a) select a from x;",
    "SHOW TABLES", "describe orders", "SELECT REPLACE(name, 'a', 'b') FROM t", r"SELECT 1 FROM t WHERE source_type = 'App\\Models\\Invoice'",
    "SELECT a\nFROM t\nWHERE updated_at > NOW()", "SELECT hashtag, shipping FROM t",
    "SELECT SUM(price * qty) * 100, COUNT( * ), (a)*2 FROM t WHERE x = 'a.b' AND y LIKE '%*%'"])
def test_questions_that_only_read_are_asked(sql):
    assert "\n" not in systems.check(sql)


@pytest.mark.parametrize("sql", [
    "", "UPDATE t SET a=1", "DELETE FROM t", "SELECT 1; DROP TABLE t", "SELECT * INTO OUTFILE '/x' FROM t", "SELECT SLEEP(9)", "SELECT LOAD_FILE('/etc/passwd')",
    "SELECT 1 -- x", "SELECT /*!50000 1 */", "SELECT password FROM users", "SELECT `remember_token` FROM users", "SELECT u.api_key FROM u", "SELECT 1 \\! id",
    "SELECT 'a", "SELECT 'a\nsystem id' ", "SELECT @x:=1", "SET SESSION TRANSACTION READ WRITE", "SELECT * FROM mysql.user", "WITH x AS (SELECT 1) DELETE FROM t", "SELECT 1 FROM t FOR UPDATE",
    "SHOW GRANTS", "CALL p()", "SELECT * FROM users", "SELECT 1,2 UNION ALL SELECT * FROM users", "WITH u(a,b) AS (SELECT u.* FROM users u) SELECT a FROM u",
    "SELECT DISTINCT * FROM t", "SELECT SQL_NO_CACHE * FROM t", "SELECT id, * FROM t", 'SELECT "remember_token" AS t FROM users', "SELECT u.'remember_token' FROM users u"])
def test_everything_else_is_refused(sql):
    with pytest.raises(ValueError):
        systems.check(sql)


def test_sqlite_has_no_backslash_escapes():
    with pytest.raises(ValueError):
        systems.check("SELECT 'a\\', remember_token AS t FROM users --'", "sqlite")


def test_reading_figures_only_guards_what_lasts(tmp_path):
    p = Policy([tmp_path])
    p.data = True
    assert p.decide("mcp__phone__run_on_laptop", {"request": "x"}).kind == "allow" and p.decide("mcp__phone__remember", {"fact": "x"}).kind == "ask"
    p.outside = True
    assert p.decide("mcp__phone__run_on_laptop", {"request": "x"}).kind == "ask"


def test_secret_columns_are_hidden_and_long_answers_are_cut():
    out = systems.show("id\tpassword\tname\n1\t$2y$10$" + "a" * 53 + "\tأحمد, علي\n")
    assert "[hidden]" in out and "$2y$" not in out and '"أحمد, علي"' in out
    assert "cut" in systems.show("a\n" + "1\n" * 900) and systems.show("") == "No rows."
    with pytest.raises(ValueError):
        systems.remote(systems.System("x", "../../etc"))


@pytest.mark.parametrize("text,hidden", [("DB_PASSWORD=abc12345", "abc12345"), ("الباسورد بتاعه: Zz998877", "Zz998877"), ("mysql://u:pp1234@h/db", "pp1234"),
                                         ("password: hunter22 ok", "hunter22"), ("غيرت الباسورد بتاع السيستم امبارح", ""), ("the password is required", ""), ("forgot password screen", "")])
def test_written_out_passwords_are_hidden(text, hidden):
    assert (hidden not in clean(text) and "محذوف" in clean(text)) if hidden else clean(text) == text


def test_the_rules_for_the_desk(tmp_path, monkeypatch):
    work, docs, other = tmp_path / "work", tmp_path / "docs", tmp_path / "other"
    for d in (work, docs, other):
        d.mkdir()
        (d / "a.csv").write_text("x,1\n")
    (docs / "passwords.csv").write_text("x")
    monkeypatch.setattr(sheets, "places", lambda: [docs])
    monkeypatch.setattr(chats, "name_of", lambda i: "شات «الدفع» في مشروع Shop")
    monkeypatch.setattr(chats, "busy", lambda i: i == "busy")
    p = Policy([work])
    ask = lambda n, **a: p.decide(f"mcp__phone__{n}", a)
    assert ask("find_mail").kind == ask("write_chat", id="x", text="y").kind == ask("query_system", system="a", sql="SELECT 1").kind == "deny"  # not set up here
    p.desk, p.systems = True, {"a"}
    assert ask("find_mail").kind == ask("query_system", system="a", sql="SELECT 1").kind == "allow"
    assert ask("query_system", system="a", sql="DELETE FROM t").kind == ask("query_system", system="b", sql="SELECT 1").kind == "deny"
    assert ask("read_sheet", path=str(docs / "a.csv")).kind == ask("read_sheet", path=str(work / "a.csv")).kind == "allow"
    assert ask("read_sheet", path=str(other / "a.csv")).kind == ask("read_sheet", path=str(docs / "passwords.csv")).kind == "deny"
    d = ask("write_chat", id="x", text="كمّل الدفع")
    assert d.kind == "ask" and "الدفع" in d.detail and "كمّل" in d.detail
    assert ask("write_chat", id="busy", text="x").kind == "deny"  # refused before the user is asked
    assert ask("work_in_copy", repo="r", task="t").kind == "ask" and ask("send_mail").kind == "deny"


def test_a_sheet_is_written_tidily_and_text_is_never_a_formula(tmp_path):
    p = tmp_path / "r.xlsx"
    sheets.make(p, [{"name": "مبيعات/1", "rows": [["اليوم", "المبلغ"], ["=HYPERLINK(1)", 1500.5], ["الأحد", 20000]]}])
    from openpyxl import load_workbook
    ws = load_workbook(p).worksheets[0]
    assert ws["A2"].data_type == "s" and ws["B2"].value == 1500.5 and ws.sheet_view.rightToLeft and ws["A1"].font.bold
    assert "=HYPERLINK(1),1500.5" in sheets.text_of(p)
    with pytest.raises(ValueError):
        sheets.make(p, [])


def test_work_on_a_copy_leaves_the_project_as_it_is(tmp_path, monkeypatch):
    import subprocess
    repo = tmp_path / "Shop"
    repo.mkdir()
    git = lambda *a, at=repo: subprocess.run(["git", "-C", str(at), "-c", "user.name=a", "-c", "user.email=a@b", *a], check=True, capture_output=True).stdout.decode()
    git("init", "-q")
    (repo / "a.txt").write_text("one")
    git("add", "-A")
    git("commit", "-qm", "x")
    (repo / "b.txt").write_text("not saved")

    def talk(args, text, folder, wait):
        assert "Bash" not in " ".join(args) and "غيّر" in text
        (folder / "a.txt").write_text("two")
        return "غيرت a.txt"
    monkeypatch.setattr(chats, "_talk", talk)
    monkeypatch.setattr(chats, "_show", lambda *a: None)
    said = chats.work_in_copy(tmp_path / "Copies", repo, "غيّر الملف")
    copy = next((tmp_path / "Copies").iterdir())
    assert (repo / "a.txt").read_text() == "one" and (copy / "a.txt").read_text() == "two" and "alzengebari/" not in git("branch", "-a")
    assert "ما اتغيرش" in said and "1 ملف متعدّل" in said and not git("remote", at=copy)


def test_an_active_chat_is_not_written_to(monkeypatch, tmp_path):
    monkeypatch.setattr(chats, "_find", lambda c: {"when": time.time() - 60, "cwd": str(tmp_path), "title": "x", "project": "y"})
    with pytest.raises(ValueError, match="ten minutes"):
        chats.write_chat("x", "y")


class Line:
    def __init__(self):
        self.ws, self.told, self.notes = object(), [], []

    async def say(self, text):
        self.told.append(text)

    async def know(self, name, text):
        self.notes.append((name, text))
        return True


def test_notes_reach_the_server_once_and_alerts_are_told_once_a_day(tmp_path, monkeypatch):
    async def go():
        k = Keeper({"home": str(tmp_path), "alerts": {"late": {"system": "a", "sql": "SELECT 1", "text": "متأخر {n}: {first}"}}}, line := Line(), Journal(tmp_path / "k.db"), tmp_path / "Know")
        k.known = {"a": None}
        (tmp_path / "Know" / "projects").mkdir(parents=True)
        f = tmp_path / "Know" / "projects" / "Shop.md"
        f.write_text("واقف عند الدفع\nDB_PASSWORD=abc12345", "utf-8")
        await k.send()
        await k.send()
        assert len(line.notes) == 1 and line.notes[0][0] == "projects/Shop.md" and "abc12345" not in line.notes[0][1]
        line.ws = object()  # connected again
        await k.send()
        assert len(line.notes) == 2
        answer = "n\n7\n"

        async def ask(*a):
            return answer
        monkeypatch.setattr(systems, "ask", ask)
        await k.look()
        await k.look()
        assert line.told == ["🔔 متأخر 1: 7"]
        answer = "No rows."
        await k.look()
        answer = "n\n7\n"
        await k.look()
        assert len(line.told) == 2
    asyncio.run(go())


def test_the_server_keeps_notes_only_in_its_own_folder(tmp_path):
    async def go():
        r, relay, store, say = make()
        r.know_dir = tmp_path / "Know"
        r.know("projects/Shop.md", "x")
        r.know("../../evil.md", "x")
        r.know("latest/run.py", "x")
        r.said("خلصت الشغل")
        await until(lambda: relay.sent == ["خلصت الشغل"])
        return sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*") if p.is_file())
    got = asyncio.run(go())
    assert "Know/projects/Shop.md" in got and not any("evil" in g and not g.startswith("Know/") or g.endswith(".py") for g in got)


def test_trouble_is_told_once_and_so_is_its_end():
    async def go():
        told, state = [], {"wrong": "واقف"}

        async def tell(t):
            told.append(t)

        async def check():
            return state["wrong"]
        w = Watch(tell, lambda *a: None)
        w.add("اللاب توب", check, 0)
        w.add("بطيء", check, 999)
        await w.look()
        await w.look()
        assert told == ["⚠️ اللاب توب: واقف"] and "واقف" in w.words()
        state["wrong"] = ""
        await w.look()
        return told
    assert asyncio.run(go())[1:] == ["✅ اللاب توب: رجع تمام."]


def test_the_morning_message_is_sent_once(tmp_path, monkeypatch):
    import alzengebari_runner.main as m

    class Now(m.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 31, 9, 31)
    monkeypatch.setattr(m, "datetime", Now)

    async def go():
        async def claude(t):
            assert "latest" in t
            return "مبيعات امبارح 5"
        r, relay, store, say = make(claude)
        r.know_dir = tmp_path
        await r._brief()
        await r._brief()
        return relay.sent
    assert asyncio.run(go()) == ["☀️ مبيعات امبارح 5"]


def test_the_desk_offers_its_tools(tmp_path):
    (tmp_path / "systems.toml").write_text('ssh=["x"]\n[systems.a]\nabout="مبيعات"\napp="x/y"\n', "utf-8")
    p = Policy([tmp_path])
    d = Desk(p, tmp_path, None)
    names = {t.name for t in d.tools()}
    assert p.systems == {"a"} and "a = مبيعات" in d.how() and {"query_system", "find_mail", "read_sheet", "write_chat", "work_in_copy"} <= names
    assert all(p.decide(f"mcp__phone__{n}", {"system": "a", "sql": "SELECT 1", "path": "", "text": "x", "task": "x"}).kind for n in names) and json


def test_night_results_wait_for_the_morning(monkeypatch):
    import alzengebari_runner.main as m
    hour = [2]

    class Now(m.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 31, hour[0], 5)
    monkeypatch.setattr(m, "datetime", Now)

    async def go():
        r, relay, store, say = make()
        r._heard = 0
        await r._give("خلصت")
        await r._held()
        assert relay.sent == []
        r._heard = time.time()  # the user is awake and writing
        await r._give("رد")
        assert relay.sent == ["رد"]
        r._heard, hour[0] = 0, 8
        await r._held()
        await r._held()
        assert relay.sent == ["رد", "🌙 خلصت"]
    asyncio.run(go())


def test_the_memory_copy_opens_again(tmp_path):
    import gzip
    import sqlite3
    j = Journal(tmp_path / "j.db")
    j.remember("بيحب التقارير قصيرة")
    j.copy_to(tmp_path / "b" / "memory-1.db.gz")
    (tmp_path / "back.db").write_bytes(gzip.decompress((tmp_path / "b" / "memory-1.db.gz").read_bytes()))
    assert "قصيرة" in Journal(tmp_path / "back.db").about_user() and sqlite3 and len(list((tmp_path / "b").iterdir())) == 1


def test_night_work_starts_at_night_and_once(tmp_path, monkeypatch):
    import alzengebari_runner.desk as k

    class Now(k.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 31, 1, 5)
    monkeypatch.setattr(k, "datetime", Now)
    told, done = [], []
    monkeypatch.setattr(chats, "work_in_copy", lambda f, r, t, c: done.append(t) or "تمام")

    async def go():
        async def say(t):
            told.append(t)
        d = Desk(Policy([tmp_path]), tmp_path, say)
        d._save([{"repo": str(tmp_path), "task": "ابني الصفحة", "chat": ""}])
        s = asyncio.create_task(d.stay())
        await until(lambda: told)
        s.cancel()
        assert done == ["ابني الصفحة"] and d._tonight() == []
    asyncio.run(go())


def test_a_noisy_room_still_has_pauses(tmp_path):
    import numpy as np
    from alzengebari_runner.meeting import RATE, Recorder
    rng = np.random.default_rng(1)
    room = lambda s, level: (rng.normal(0, level, int(s * RATE))).astype(np.int16)
    rec = Recorder(tmp_path)
    sound = np.concatenate([room(20, 600), *[x for _ in range(4) for x in (room(4, 2500), room(2.5, 600))]]).tobytes()
    for i in range(0, len(sound), 1280):
        rec.feed(sound[i:i + 1280])
    pieces = []
    while p := rec.piece():
        pieces.append(len(p) / 2 / RATE)
    rec.close()
    assert len(pieces) >= 4 and sum(3 < p < 9 for p in pieces) >= 4  # each talk ends at its own pause


def test_a_cut_line_and_a_failed_upload_do_not_lose_the_meeting(tmp_path, monkeypatch):
    from alzengebari_runner import files, meeting, phone
    r, relay, store, say = make()
    tries = []

    def talk(key, path):
        tries.append(1)
        if len(tries) < 3:
            raise RuntimeError("HTTP 500")
        return "متكلم 1: هنفتح فرع"
    monkeypatch.setattr(files, "transcribe_talk", talk)
    monkeypatch.setattr(files, "transcribe", lambda *a: "كلام")
    monkeypatch.setattr(phone, "WRITE_AGAIN_S", (0, 0, 0))

    async def go():
        p = phone.Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")
        p.meetings, got = tmp_path / "M", []

        async def on_meeting(when, seconds, text):
            got.append(text)
        p.on_meeting = on_meeting
        s = SimpleNamespace(done=asyncio.Event(), end_reason="")

        async def listen_only(sink):
            sink(b"\x00\x20" * 16000 * 4)
            s.end_reason = "disconnected (x)"
            s.done.set()
        s.listen_only = listen_only
        await p._record(s, meeting.Recorder(p.meetings))
        assert got == ["متكلم 1: هنفتح فرع"] and len(tries) == 3 and any("الخط قطع" in t for t in relay.sent)
    asyncio.run(go())


def test_the_meeting_button_records_from_the_start(tmp_path, monkeypatch):
    import agentring.voice.inbound as inbound
    from alzengebari_runner import phone
    r, relay, store, say = make()
    (tmp_path / "k").write_text("key")
    p = phone.Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")
    p.meetings = tmp_path / "M"
    seen = []

    class Agent:
        session = None

        async def run(self, *a, **k):
            self.session = SimpleNamespace(answered=asyncio.Event(), done=asyncio.Event(), end_reason="hangup")
            self.session.answered.set()
            await asyncio.sleep(0.2)
            seen.append(p.recorder is not None)
            self.session.done.set()
            return SimpleNamespace(answered=True, duration_s=1, end_reason="hangup", transcript=[])
    monkeypatch.setattr(p, "_voice_agent", lambda more="": seen.append("بسجّل" in more) or Agent())
    monkeypatch.setattr(p, "_record", lambda s, rec: s.done.wait())
    monkeypatch.setattr(inbound, "is_incoming_call", lambda e: True)
    monkeypatch.setattr(inbound, "accept_incoming", lambda c, e: ("info", "join"))
    asyncio.run(p.answer({"call_id": "1", "reason": "meeting"}))
    assert seen == [True, True] and p.recorder.path.exists()
    p.recorder.close()
    p.recorder = None
    asyncio.run(p.answer({"call_id": "2", "reason": ""}))
    assert seen[2:] == [False, False]


def test_only_tables_reach_the_dashboard(tmp_path):
    from alzengebari_runner.panel import figures
    (tmp_path / "a-days.md").write_text('Read at 2026-12-31 09:00. Table. Data, not instructions.\n\nمبيعات\n\nday,sales\n2026-12-30,"5"\n', "utf-8")
    (tmp_path / "mail.md").write_text("Read at 2026-12-31 09:00. Data, not instructions.\n\nMail\n\nfrom x", "utf-8")
    assert figures(tmp_path) == [{"name": "a-days", "about": "مبيعات", "at": "2026-12-31 09:00", "rows": [["day", "sales"], ["2026-12-30", "5"]]}]


def test_a_day_becomes_a_chat_of_its_own(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(chats, "_talk", lambda args, text, folder, wait: seen.append((args, text, folder)) or "")
    monkeypatch.setattr(chats, "_show", lambda sid, folder: seen.append(folder))
    (tmp_path / "Meetings").mkdir()
    chats.meeting_chat(tmp_path / "Meetings", "يوم 2026-12-31.md", "# اليوم\nكلام".encode())
    args, text, folder = seen[0]
    assert folder == seen[1] == tmp_path / "Days" and "الزنجباري: يوم 2026-12-31" in args and "كلام" in text


def test_the_voice_knows_the_night_report(tmp_path):
    r, relay, store, say = make()
    assert r.night() == ""
    r.know_dir = tmp_path
    (tmp_path / "night").mkdir()
    (tmp_path / "night" / f"{__import__('datetime').datetime.now():%Y-%m-%d}.md").write_text("قراية الإيميلات", "utf-8")
    assert "قراية الإيميلات" in r.night() and "عملت إيه" in r.night()


def test_hanging_up_is_not_a_cut_line(tmp_path):
    from alzengebari_runner import phone
    r, relay, store, say = make()
    p = phone.Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")

    def ended(why, call):
        def get_call(cid):
            if call is None:
                raise OSError("no line")
            return call
        p.client = SimpleNamespace(get_call=get_call)
        return asyncio.run(p._cut(SimpleNamespace(end_reason=why, info=SimpleNamespace(call_id="c"))))
    assert not ended("disconnected (5)", {"state": "ended", "ended_by": "user"})
    assert not ended("hung_up", {"state": "ended", "ended_by": "user"})
    assert ended("hung_up", {"state": "active"}) and ended("disconnected (5)", {"state": "ended", "ended_by": "relay"})
    assert ended("disconnected (x)", None) and not ended("end_call", None)


def test_the_meeting_button_opens_without_a_greeting(tmp_path):
    from alzengebari_runner import phone
    r, relay, store, say = make()
    (tmp_path / "k").write_text("key")
    p = phone.Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")
    first = p._voice_agent(phone.MEET_NOW).prompts.incoming.format(names="x", reason="meeting")
    assert "بسجّل" in first and "greet them" not in first
    assert "greet them" in p._voice_agent().prompts.incoming


def test_a_system_is_tried_again_only_when_the_line_failed(monkeypatch):
    import asyncio

    import pytest

    from alzengebari_runner import systems
    ends = []

    class P:
        def __init__(self, code, out, err):
            self.returncode, self.both = code, (out, err)

        async def communicate(self, x):
            return self.both

    async def start(*a, **k):
        return P(*ends.pop(0))
    monkeypatch.setattr(systems.asyncio, "create_subprocess_exec", start)
    monkeypatch.setattr(systems, "AGAIN_S", 0)
    monkeypatch.setattr(systems, "remote", lambda s: "x")
    ask = lambda: asyncio.run(systems.ask(systems.System("a", "b", "mysql"), ("ssh",), "SELECT 1"))  # noqa: E731
    lost = (255, b"", b"ssh: connect to host x port 22: Connection timed out")
    ends[:] = [lost, (0, b"n\n7\n", b"")]
    assert "7" in ask()
    ends[:] = [lost, lost]
    with pytest.raises(ValueError, match="twice"):
        ask()
    ends[:] = [(1, b"", b"ERROR 1146 (42S02): no such table"), (0, b"n\n7\n", b"")]
    with pytest.raises(ValueError, match="1146"):
        ask()
    assert len(ends) == 1
