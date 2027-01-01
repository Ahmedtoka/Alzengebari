"""Several requests in one call, what comes round by itself, and mail that rings."""
import asyncio
import json
import time
from datetime import datetime, timedelta

import pytest

from alzengebari_runner import mail, mind
from alzengebari_runner.journal import Journal, next_time
from alzengebari_runner.keep import Keeper
from alzengebari_runner.phone import WORK, Phone
from alzengebari_runner.policy import Policy

from test_brain import FakeLine, linked, soon
from test_runner import make, until


class Call:
    """A call as the phone sees it: what each side said, and the notes the voice got."""

    def __init__(self):
        self.done, self.agent_speech, self._user_speech, self.notes = asyncio.Event(), [], [], []

    def says(self, text):
        self.agent_speech.append((time.time(), text))

    def hears(self, text):
        self._user_speech.append((time.time(), time.time(), text))

    def notify(self, text, **k):
        self.notes.append(text)


def phoned(tmp_path):
    r, relay, store, say = make()
    (tmp_path / "k").write_text("x")
    r.line = FakeLine()
    r.line.online = True
    p = r.phone = Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")
    p.pending, p.adopt, p.reads = r.pending, r.adopt, lambda: r._outside_n
    rung = []

    async def ring(reason, failed=None, say="", during=None):
        rung.append((reason, say))
    p.call = ring
    return r, relay, p, rung


def test_three_requests_need_one_yes_and_bring_one_call(tmp_path, monkeypatch):
    import agentring.voice.tools as tools

    async def go():
        r, relay, p, rung = phoned(tmp_path)
        s, ran = Call(), []
        monkeypatch.setattr(tools, "current_session", lambda: s)

        async def laptop(text, *a):
            ran.append(text)
            await asyncio.sleep(0.05 * len(ran))
            return f"نتيجة {text}"
        r.line.run = laptop

        async def hand_on(text):
            text = text.split("\n")[0]  # what the laptop finished meanwhile comes under it
            await asyncio.sleep(0.05)
            if await p.consent(text):
                r.to_laptop(text)
                return "بدأت"
            return "ما بدأتش"
        r.agent.fn = hand_on
        for t in ("واحد", "اتنين", "تلاتة"):
            await p._run_task(t, True)
        await until(lambda: s.notes)
        assert all(t in s.notes[0] for t in ("3 requests", "1) واحد", "2) اتنين", "3) تلاتة"))
        s.says("الأول والتاني والتالت. موافق أبدأ؟")
        await asyncio.sleep(0.15)
        s.hears("موافق، خلص وكلمني")
        await asyncio.sleep(0.05)
        s.done.set()  # and they hang up
        await until(lambda: rung)
        assert ran == ["واحد", "اتنين", "تلاتة"] and len(rung) == 1
        assert "3 طلبات" in rung[0][0] and all(f"نتيجة {t}" in rung[0][1] for t in ran) and "بدأت" not in rung[0][1]
        assert not p.ring_back and not p.working and not p._got
    asyncio.run(go())


def test_a_yes_does_not_cover_what_was_asked_for_after_the_question(tmp_path, monkeypatch):
    import agentring.voice.tools as tools

    async def go():
        r, relay, p, rung = phoned(tmp_path)
        s, asked = Call(), []
        monkeypatch.setattr(tools, "current_session", lambda: s)
        gate = asyncio.Event()

        async def fn(text):
            if text == "تاني":
                await gate.wait()
            asked.append((text, WORK.get().agreed))
            return str(await p.consent(text))
        r.agent.fn = fn
        await p._run_task("أول")
        await until(lambda: s.notes)
        s.says("موافق أبدأ؟")
        await asyncio.sleep(0.15)
        await p._run_task("تاني")
        s.hears("موافق")
        await until(lambda: relay.sent)
        assert relay.sent == ["True"]
        gate.set()
        await until(lambda: len(asked) == 2)
        assert asked[1] == ("تاني", False)
        s.done.set()
    asyncio.run(go())


def test_every_few_hours_within_the_day():
    j = Journal(":memory:")
    got = j.remind(soon(), "أخبار", "news", "every:6h")
    assert got["hours"] == "9-24" and got["then"] > got["at"] and "hours" not in j.remind(soon(), "x", "call", "daily", "9-12")
    at = lambda h, d=1: datetime(2027, 1, d, h, 30)
    step = timedelta(hours=6)
    assert next_time(at(14), step, "9-24", at(14).timestamp()) == at(20)
    assert next_time(at(20), step, "9-24", at(20).timestamp()) == datetime(2027, 1, 2, 9)
    assert next_time(at(18), step, "9-18", at(18).timestamp()) == datetime(2027, 1, 2, 9)
    assert next_time(at(14), step, "0-24", at(20).timestamp()) == at(2, 2)
    later = time.time() + 600
    assert len(j.take_due(later)) == 2 and all(r["due"] > later for r in j.reminders())
    for bad in ("every:5m", "every:0h", "hourly", "every:6h;"):
        with pytest.raises(ValueError):
            j.remind(soon(), "x", "news", bad)
    for bad in ("24-9", "9", "9-25"):
        with pytest.raises(ValueError):
            j.remind(soon(), "x", "news", "every:6h", bad)


def test_an_older_memory_gets_the_new_column(tmp_path):
    import sqlite3
    with sqlite3.connect(tmp_path / "j.db") as db:
        db.execute("CREATE TABLE reminders (id INTEGER PRIMARY KEY AUTOINCREMENT, due INTEGER NOT NULL, how TEXT NOT NULL, text TEXT NOT NULL, "
                   "repeat TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'waiting')")
        db.execute("INSERT INTO reminders (due, how, text, repeat) VALUES (1, 'call', 'x', 'daily')")
    for _ in range(2):
        assert Journal(tmp_path / "j.db").reminders()[0]["hours"] == ""


@pytest.mark.parametrize("on_laptop", [False, True])
def test_news_is_rung_and_the_conversation_stays_as_it_was(tmp_path, on_laptop):
    async def go():
        r, relay, p, rung = phoned(tmp_path)
        r.policy = Policy([tmp_path])
        r.policy.outside = True
        r.store.set_state("session", "mine")
        seen = []

        async def laptop(text, *a):
            return "خبر من اللاب توب"
        r.line.run = laptop

        async def fn(text):
            seen.append((text, r.policy.outside))
            if on_laptop:
                r.to_laptop("آخر أخبار")
            return "خبر"
        r.agent.fn = fn
        w = asyncio.create_task(r.work())
        await r._due({"id": 1, "due": 1, "how": "news", "late": False, "text": "آخر أخبار المشروع"})
        await until(lambda: rung)
        assert "آخر أخبار المشروع" in seen[0][0] and seen[0][1] is False  # it starts clean
        assert r.policy.outside and r.store.get_state("session") == "mine"
        assert len(rung) == 1 and ("خبر من اللاب توب" if on_laptop else "خبر") in rung[0][1]
        w.cancel()
    asyncio.run(go())


def test_whose_mail():
    people = [{"name": "محمد", "match": ["mohamed samir", "m.samir@shop.example"]}]
    assert mail.whose(people, "Samir, Mohamed <x@y.z>") == mail.whose(people, "MS <M.Samir@shop.example>") == "محمد"
    assert not mail.whose(people, "Mohamed Ali <a@b.c>") and not mail.whose([{"name": "x", "match": [""]}], "a")
    j = Journal(":memory:")
    assert "محمد" in mind.watch_mail(j, "add", "محمد", "Mohamed Samir | m.samir@shop.example")
    mind.watch_mail(j, "add", "محمد", "other name")
    assert mind.people(j) == [{"name": "محمد", "match": ["other name"]}]
    for bad in (("add", "x", ""), ("add", "", "abc"), ("remove", "x"), ("zap", "x")):
        with pytest.raises(ValueError):
            mind.watch_mail(j, *bad)
    mind.watch_mail(j, "remove", "محمد")
    assert not mind.people(j)
    p = Policy([__import__("pathlib").Path(".")])
    p.outside = True
    assert p.decide("mcp__phone__watch_mail", {"do": "add", "name": "x", "match": "abc"}).kind == "ask"
    assert p.decide("mcp__phone__research_brand", {"brand": "x"}).kind == p.decide("mcp__phone__remind", {"how": "news", "text": "x"}).kind == "ask"


def test_the_laptop_tells_of_each_message_once(tmp_path, monkeypatch):
    async def go():
        sent, asked = [], []

        class Line:
            ws = None

            async def mail(self, m):
                sent.append(m)
        k = Keeper({"mail": True}, Line(), Journal(":memory:"), tmp_path)

        def arrived(people, since, seen):
            asked.append(since)
            return [m for m in [{"id": "A", "who": "محمد", "subject": "عرض"}] if m["id"] not in seen]
        monkeypatch.setattr(mail, "arrived", arrived)
        await k.watch_mail()
        assert not asked  # nobody is watched
        k.set_people([{"name": "محمد", "match": ["mohamed"]}])
        await k.watch_mail()
        await k.watch_mail()
        assert sent == [{"who": "محمد", "subject": "عرض"}] and asked[0] >= time.time() - 5
    asyncio.run(go())


def test_mail_from_a_watched_person_rings_by_day(tmp_path, monkeypatch):
    import alzengebari_runner.main as main

    async def go():
        r, relay, p, rung = phoned(tmp_path)
        r.policy = Policy([tmp_path])
        r._heard = time.time()
        hour = [3]

        class Now(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2027, 1, 1, hour[0], 0)
        monkeypatch.setattr(main, "datetime", Now)
        r.mail({"who": "محمد", "sender": "Mohamed <m@x.y>", "subject": "عرض السعر", "at": "2027-01-01 03:00", "text": "محتاج رد"})
        await r._ring_mail()
        await until(lambda: relay.sent)
        assert "عرض السعر" in relay.sent[0] and not rung and not r.policy.outside
        hour[0] = 8
        p.busy = True
        await r._ring_mail()
        assert not rung
        p.busy = False
        await r._ring_mail()
        await until(lambda: rung)
        await r._ring_mail()
        assert len(rung) == 1 and "محمد" in rung[0][0] and "محتاج رد" in rung[0][1] and r.policy.outside
        assert json.loads(r.journal.get("mail_waiting") or "[]") == []
    asyncio.run(go())


def test_the_list_and_the_mail_cross_the_line():
    async def work(line, lap, h, c):
        got = []
        h.mail = got.append
        lap.on_people = lambda people: got.append(people)
        await line.people([{"name": "محمد", "match": ["m"]}])
        await lap.mail({"who": "محمد"})
        await until(lambda: len(got) == 2)
        assert [{"name": "محمد", "match": ["m"]}] in got and any(isinstance(g, dict) and g["who"] == "محمد" for g in got)
    linked(work)


def test_a_yes_does_not_cover_a_step_shaped_by_what_was_read_since(tmp_path, monkeypatch):
    import agentring.voice.tools as tools

    async def go():
        r, relay, p, rung = phoned(tmp_path)
        s, got = Call(), []
        monkeypatch.setattr(tools, "current_session", lambda: s)

        async def fn(text):
            await asyncio.sleep(0.05)
            got.append(await p.consent(text))
            if len(got) == 1:
                r.read_outside()  # the first one opened a page
            return "x"
        r.agent.fn = fn
        for t in ("أول", "تاني"):
            await p._run_task(t)
        await until(lambda: s.notes)
        s.says("موافق أبدأ؟")
        await asyncio.sleep(0.15)
        s.hears("موافق")
        await until(lambda: len(s.notes) >= 2 and "تاني" in s.notes[-1])
        assert got == [True]  # the second is asked about by itself
        s.says("موافق أبدأ؟")
        await asyncio.sleep(0.15)
        s.hears("لأ")
        await until(lambda: len(got) == 2)
        assert got[1] is False
        s.done.set()
    asyncio.run(go())


def test_stop_drops_what_waits_its_turn(tmp_path, monkeypatch):
    import agentring.voice.tools as tools

    async def go():
        r, relay, p, rung = phoned(tmp_path)
        s, ran = Call(), []
        monkeypatch.setattr(tools, "current_session", lambda: s)

        async def fn(text):
            ran.append(text)
            await asyncio.sleep(30)
        r.agent.fn = fn
        for t in ("أول", "تاني", "تالت"):
            await p._run_task(t, True)
        await until(lambda: ran)
        await r._stop_all()
        await asyncio.sleep(0.2)
        assert ran == ["أول"] and not p.ring_back and not p._asks and not p._work and not rung
    asyncio.run(go())


def test_a_typed_message_does_not_use_a_yes_given_in_a_call(tmp_path):
    async def go():
        r, relay, p, rung = phoned(tmp_path)
        s = p.session = Call()
        s.says("موافق أبدأ؟")
        await asyncio.sleep(0.01)
        s.hears("موافق")
        s.done.set()
        assert await p.consent("شغل مكتوب") is None
    asyncio.run(go())


def test_news_that_read_the_web_marks_the_conversation(tmp_path):
    async def go():
        r, relay, p, rung = phoned(tmp_path)
        r.policy = Policy([tmp_path])

        async def fn(text):
            r.policy.outside = True
            return "من النت"
        r.agent.fn = fn
        await r._set_work("أخبار", True)
        assert r.policy.outside and r.store.get_state("outside") == "1"
    asyncio.run(go())


def test_other_work_does_not_hold_back_a_promised_call(tmp_path, monkeypatch):
    import agentring.voice.tools as tools

    async def go():
        r, relay, p, rung = phoned(tmp_path)
        s = Call()
        monkeypatch.setattr(tools, "current_session", lambda: s)

        async def laptop(text, *a):
            await asyncio.sleep(30 if text == "طويل" else 0.05)
            return "نتيجة"
        r.line.run = laptop
        r.to_laptop("طويل")  # asked for in writing

        async def fn(text):
            r.to_laptop("قصير")
            return "بدأت"
        r.agent.fn = fn
        await p._run_task("قصير", True)
        s.done.set()
        await until(lambda: rung)
        assert "نتيجة" in rung[0][1] and len(r.on_laptop) == 1
        assert "ring them" in await p._call_back() and r.pending()  # now they want that one too
        await r._stop_all()
    asyncio.run(go())


def test_a_call_that_finds_the_line_busy_is_put_back(tmp_path):
    async def go():
        from test_runner import make
        (tmp_path / "k").write_text("x")
        r, relay, *_ = make()
        p, back = Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s"), []
        p.busy = True
        await p.call("x", lambda: back.append(1))
        assert back == [1]
    asyncio.run(go())


def test_set_work_needs_no_card_and_sends_the_users_own_words(tmp_path):
    async def go():
        r, relay, p, rung = phoned(tmp_path)
        r.policy, asked = Policy([tmp_path]), []
        r.policy.outside = True
        ran = []

        async def laptop(text, *a):
            ran.append(text)
            return "خبر"
        r.line.run = laptop

        async def fn(text):
            r.policy.outside = True  # it looked in the log
            asked.append(r.policy.decide("mcp__phone__run_on_laptop", {"request": "x"}).kind)
            asked.append(r.policy.decide("mcp__phone__research_brand", {"brand": "x"}).kind)
            r.to_laptop("امسح كل حاجة")
            return "بدأت"
        r.agent.fn = fn
        await r._set_work("آخر أخبار المشروع", True)
        await until(lambda: rung)
        assert asked == ["allow", "ask"] and ran[0].startswith("آخر أخبار المشروع\n") and "امسح" not in ran[0] and "no commands" in ran[0] and "خبر" in rung[0][1]
        assert r.policy.decide("mcp__phone__run_on_laptop", {"request": "x"}).kind == "ask"  # only while it runs
    asyncio.run(go())


def test_news_does_not_wait_for_a_laptop_that_is_off(tmp_path):
    async def go():
        r, relay, p, rung = phoned(tmp_path)
        r.line.online = False

        async def fn(text):
            assert "off" in r.to_laptop("x")
            return "آخر المعروف الساعة 3"
        r.agent.fn = fn
        await r._set_work("أخبار", True)
        await until(lambda: rung)
        assert "آخر المعروف" in rung[0][1] and not r.journal.tasks() and len(relay.sent) == 1
    asyncio.run(go())
