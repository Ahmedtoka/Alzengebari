"""What must not get lost in a call: a yes, a request, and the end of a meeting."""
import asyncio
import time
from types import SimpleNamespace

import numpy as np

from alzengebari_runner import meeting, pdf, phone
from alzengebari_runner.phone import Phone
from alzengebari_runner.policy import START_WORK
from test_runner import make, until


def line(**more):
    s = SimpleNamespace(done=asyncio.Event(), transcript=[], partial={"agent": "", "user": ""}, _user_speech=[], agent_speech=[], notes=[], **more)
    s.notify = lambda text, **k: s.notes.append(text)
    return s


def test_a_question_that_runs_over_the_waiting_time_still_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "ASK_WITHIN", 0.4)

    async def go():
        p = Phone(None, None, None, key_file=tmp_path / "k", state_file=tmp_path / "s")
        s = p.session = line()
        later = asyncio.get_running_loop().call_later
        later(0.3, lambda: s.agent_speech.append((time.time(), "هبص على المشروع. موافق ")))
        later(0.6, lambda: s.agent_speech.append((time.time(), "ابدأ؟")))  # spelled its own way, after the time was up
        later(0.9, lambda: s._user_speech.append((time.time(), 0, "موافق")))
        return await asyncio.wait_for(p.consent("شوف الفروع"), 5)
    assert asyncio.run(go()) is True


def test_a_yes_counts_while_the_card_is_up_and_hanging_up_rings(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "ASK_WITHIN", 0.05)

    async def go(says):
        r, relay, store, say = make()
        p = r.phone = Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")
        s = p.session = line()
        p.from_call = True
        rung = []

        async def ring_again(what):
            rung.append(what)
            return True
        p._ask_again = ring_again
        w = phone.Work("شوف الفروع", time.time())
        p._asks.append(w)
        phone.WORK.set(w)
        t = asyncio.create_task(r.ask(START_WORK, "شوف الفروع"))
        await until(lambda: any("🔐" in m for m in relay.sent))  # the voice never asked: a card is up
        assert not t.done()
        if says:
            s.agent_speech.append((time.time(), "موافق أبدأ؟"))
            await asyncio.sleep(0.05)
            s._user_speech.append((time.time(), 0, "موافق"))
        else:
            s.done.set()
        return await asyncio.wait_for(t, 5), rung
    assert asyncio.run(go(True)) == (True, [])
    ok, rung = asyncio.run(go(False))
    assert ok and rung == ["شوف الفروع"]


def test_a_request_the_voice_forgot_is_done_after_the_call(tmp_path):
    async def go(answer):
        seen = []

        async def claude(t):
            seen.append(t)
            return answer
        r, relay, store, say = make(claude)
        p = r.phone = Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")
        p.handed = ["آخر أخبار المشروع"]
        said = [("user", "ابعتلي ملخص الميتينج ملف PDF وبعدين قولي آخر أخبار المشروع وكلمني لما تخلص"), ("agent", "حاضر")]
        p._check(said)
        await until(lambda: seen)
        await asyncio.sleep(0.1)
        p._check([("user", "خلاص شكرا"), ("agent", "مع السلامة")])
        p._recorded = True
        p._check(said)
        await asyncio.sleep(0.1)
        assert len(seen) == 1 and "- آخر أخبار المشروع" in seen[0] and "إنت: ابعتلي ملخص" in seen[0]
        return relay.sent
    assert asyncio.run(go("NONE")) == []
    assert asyncio.run(go("ده طلب قلته")) == ["ده طلب قلته"]


def test_work_is_never_said_to_have_begun_while_it_waits_for_a_yes(tmp_path):
    async def go():
        async def slow(t):
            return t
        p = Phone(None, lambda t: asyncio.sleep(0), slow, key_file=tmp_path / "k", state_file=tmp_path / "s")
        s = p.session = line()
        s.agent_speech.append((time.time() - 2, "موافق أبدأ؟"))
        s._user_speech.append((time.time() - 1, 0, "موافق"))
        p.held = True  # that yes was for other work
        return await p._run_task("حاجة تانية")
    got = asyncio.run(go())
    assert got.startswith("Received") and "never say it has begun" in got


def test_closing_a_meeting_is_asked_first(tmp_path, monkeypatch):
    loud = (np.sin(np.arange(16000 * 2) / 5) * 8000).astype(np.int16).tobytes()
    quiet = b"\0" * 32000 * 2
    monkeypatch.setattr(phone.spare, "speak", lambda key, text, voice: b"\1\0" * 2400)

    async def go(words):
        p = Phone(None, None, None, key_file=tmp_path / "k", state_file=tmp_path / "s", spare_file=tmp_path / "g")
        (tmp_path / "g").write_text("x")
        p.meetings = tmp_path / "Meetings"
        left, played = list(words), []
        p.hear = lambda *a: left.pop(0)
        s = line(ended="")
        s.play = played.append

        async def listen_only(sink):
            s.sink = sink
        s.listen_only = listen_only
        s.finish = lambda why: (setattr(s, "ended", why), s.done.set())

        async def written(*a):
            pass
        p.write_out = written
        t = asyncio.create_task(p._record(s, meeting.Recorder(p.meetings)))
        await asyncio.sleep(0.05)
        for _ in words:
            n = len(left)
            for part in (loud, quiet):
                for i in range(0, len(part), 1280):
                    s.sink(part[i:i + 1280])
            await until(lambda: len(left) < n)  # noqa: B023
            await asyncio.sleep(0.05)
        s.done.set()
        await t
        return s.ended, len(played)
    assert asyncio.run(go(["عايزين نفتح فرع", "اقفل يا زنجباري", "آه"])) == ("meeting_over", 1)
    assert asyncio.run(go(["infla Zyngaberry", "لأ لسه", "آه تمام"])) == ("", 1)  # a later yes to somebody else closes nothing
    assert asyncio.run(go(["المحل هيقفل بدري", "آه"])) == ("", 0)


def test_hearing_that_they_may_want_to_close():
    for said in ("اقفل يا زنجباري", "وخلاص ممكن نقفل يعني Zyngaberry.", "كده إحنا خلصنا الـ meeting وتقدر نقفل الـ meeting دلوقتي."):
        assert meeting.may_be_over(said), said
    for said in ("الزنجباري ده هيقفل المحل", "هنقفل الحساب مع المورد", "متأكد إنك عايزني أقفل؟"):
        assert not meeting.may_be_over(said), said
    assert meeting.closes("متأكد إنك عايزني أقفل؟") is None  # our own voice from their speaker
    assert meeting.closes("متأكد إنك عايزني أقفل؟ آه خلاص مفيش مشكلة") and meeting.closes("لأ كمل") is False


def test_a_text_becomes_a_pdf(tmp_path):
    p = tmp_path / "Reports" / "a.pdf"
    pdf.make(p, "ملخص", "## الأرقام\n- إجمالي 13,864 order\n1. نراجع\nPlain line\n" + "كلام طويل " * 900)
    data = p.read_bytes()
    assert data.startswith(b"%PDF") and data.count(b"/Type /Page\n") > 1


def test_a_spoken_sentence_comes_bare_from_either_kind_of_answer():
    import base64
    import io
    import wave

    import httpx

    from alzengebari_runner import spare
    bare, out = b"\1\0" * 100, io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setparams((1, 2, 24_000, 0, "NONE", ""))
        w.writeframes(bare)
    for sound in (bare, out.getvalue()):
        answer = {"candidates": [{"content": {"parts": [{"inlineData": {"data": base64.b64encode(sound).decode()}}]}}]}
        seen = []

        def reply(req):
            seen.append(req.url.path)  # noqa: B023
            return httpx.Response(200, json=answer) if len(seen) > 1 else httpx.Response(429)  # noqa: B023
        assert spare.speak("k", "آه", "v", transport=httpx.MockTransport(reply)) == bare and len(seen) == 2


def test_a_yes_handed_over_as_new_work_is_not_taken(tmp_path, monkeypatch):
    async def go(said):
        ran = []

        async def work(t):
            ran.append(t)
            return t
        p = Phone(None, lambda t: asyncio.sleep(0), work, key_file=tmp_path / "k", state_file=tmp_path / "s")
        p.call = lambda *a, **k: asyncio.sleep(0)
        s = p.session = line()
        monkeypatch.setattr("agentring.voice.tools.current_session", lambda: s)
        t = asyncio.create_task(p._ask_aloud(s, "note"))
        await asyncio.sleep(0.05)
        s.agent_speech.append((time.time(), "محتاجة إذنك أشوف التعديلات. موافق أبدأ؟"))
        await asyncio.sleep(0.15)
        s._user_speech.append((time.time(), 0, said))
        first = await p._run_task("شوف التعديلات", True)
        await asyncio.sleep(0.05)
        took, kept = list(ran), p.ring_back
        again = await p._run_task("حاجة تانية خالص")
        await asyncio.sleep(0.05)
        t.cancel()
        return first, took, kept, again, ran[-1], p.handed
    first, took, kept, again, last, handed = asyncio.run(go("موافق."))
    assert first == phone.ALREADY and took == [] and kept and last == "حاجة تانية خالص" and handed == ["حاجة تانية خالص"] and again != phone.ALREADY
    first, took, *_ = asyncio.run(go("موافق وكمان ابعتلي تقرير المبيعات"))
    assert first != phone.ALREADY and took == ["شوف التعديلات"]


def test_a_card_that_ran_out_does_not_take_away_a_promised_result(tmp_path):
    async def go(picks_up):
        r, relay, store, say = make()
        r.approvals._timeout = 0.03
        p = r.phone = Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")
        p.ring_back, rang = True, []

        async def call(reason, say="", **k):
            rang.append(say)
            return picks_up
        p.call = call
        await p.tell("آخر تحديث كان المغرب", final=False)  # ready, while a card for other work is still up
        assert not await r.ask(START_WORK, "شوف الملفات")
        await p.tell("ما اتعملش", final=True)
        assert len(rang) == 1 and "آخر تحديث كان المغرب" in rang[0]
        s = p.session = line()
        told = await p._recent_work()
        return told, p._untold, await p._call_back(), s
    told, left, back, _ = asyncio.run(go(False))  # not answered: they hear it when they call
    assert "آخر تحديث كان المغرب" in told and not left and back.startswith(phone.JUST_DONE)
    assert "آخر تحديث كان المغرب" not in asyncio.run(go(True))[0]


def test_asked_to_ring_back_with_nothing_going_on_still_brings_a_call(tmp_path):
    async def go(ask):
        seen, rang = [], []

        async def claude(t):
            seen.append(t)
            return "آخر تحديث كان المغرب"
        r, relay, store, say = make(claude)
        p = r.phone = Phone(relay, r.reply, r.execute, key_file=tmp_path / "k", state_file=tmp_path / "s")

        async def call(reason, say="", **k):
            rang.append(say)
            return True
        p.call = call
        s = p.session = line()
        if ask:
            assert "Nothing" in await p._call_back()
        s.done.set()
        p._check([("user", "كنت طلبت منك حاجات وما بعتليش"), ("agent", "هراجع"), ("user", "خلاص وكلمني")])
        await asyncio.sleep(0.2)
        return seen, rang, p.ring_back
    seen, rang, left = asyncio.run(go(True))
    assert len(seen) == 1 and phone.PROMISED in seen[0] and len(rang) == 1 and "المغرب" in rang[0] and not left
    assert asyncio.run(go(False)) == ([], [], False)


def test_what_was_done_lately_is_known_in_a_call():
    r, *_ = make()
    r.journal.add("answer", "رد الزنجباري", "NONE")
    r.journal.add("memory", "حفظ معلومة", "سر")
    r.journal.add("laptop", "نتيجة: آخر تحديث", "اترفع المغرب")
    r.on_laptop.add(r.journal.add_task("شغل شغال"))
    r.journal.set_task(1, "running")
    got = r.recent()
    assert "Still going on: شغل شغال" in got and "اترفع المغرب" in got and "NONE" not in got and "سر" not in got


def test_the_voice_is_told_when_it_goes_on_after_they_ended_the_call(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "OVER_S", 0.2)

    async def go(said, working=True, closing=0):
        p = Phone(None, None, None, key_file=tmp_path / "k", state_file=tmp_path / "s")
        if working:
            p._asks.append(phone.Work("شوف الإيميل", time.time()))
        s = line(_hangup_at=closing)
        t = asyncio.create_task(p._hang_up(SimpleNamespace(session=s)))
        for part in said:
            s._user_speech.append((time.time(), 0, part))
        await asyncio.sleep(1)
        s.done.set()
        await t
        return len(s.notes), p.ring_back

    async def all_of():
        return await asyncio.gather(go(["طب خلاص ", "هكلمه."]), go(["المفروض تقفل"], working=False), go(["خلص وكلمني"], closing=1), go(["إيه آخر إيميل جالي؟"]), go(["المحل بيقفل إمتى؟"]))
    assert asyncio.run(all_of()) == [(1, True), (1, False), (0, False), (0, False), (0, False)]


def test_ways_of_ending_a_call():
    for said in ("خلص وكلمني", "خلاص وكلمني", "خلصه وكلمني.", "خلص كله وكلمني", "اقفل", "اقفل إنت", "طب اقفل بقى"):
        assert phone._OVER.search(said), said
    for said in ("كلم أحمد", "خلاص تمام", "هيقفل الحساب", "اديني البريف", "قفلة اليوم كام"):
        assert not phone._OVER.search(said), said
    assert phone._verdict("موافق، خلاص هكلمه") == "yes" and phone._verdict("لأ") == "no"


def test_the_brief_of_today_and_what_is_new_are_told_at_once(tmp_path):
    r, *_ = make()
    p = Phone(None, None, None, key_file=tmp_path / "k", state_file=tmp_path / "s")
    p.reports = r.reports
    assert "No brief" in asyncio.run(p._today())
    r.journal.add("laptop", "نتيجة: تحديث", "مش البريف")
    r.journal.add("report", "ملخص الصبح", "مبيعات امبارح")
    got = asyncio.run(p._today())
    assert "مبيعات امبارح" in got and "مش البريف" not in got
    assert "بريف النهارده" in asyncio.run(p._updates())


def test_the_line_stays_open_for_an_answer_to_a_question_asked_while_hanging_up(tmp_path, monkeypatch):
    monkeypatch.setattr(phone, "REPLY_S", 1.5)

    async def go(answers, held=True):
        p = Phone(None, None, None, key_file=tmp_path / "k", state_file=tmp_path / "s")
        p.held = held
        start = time.time()
        s = line(_hangup_at=start)
        s.agent_speech.append((start, "هفتح الإيميل. موافق أبدأ؟ مع السلامة"))
        t = asyncio.create_task(p._hang_up(SimpleNamespace(session=s)))
        await asyncio.sleep(0.7)
        if answers:
            s._user_speech.append((time.time(), 0, "موافق"))
        await asyncio.sleep(1.8)
        s.done.set()
        await t
        return s._hangup_at - start, len(s.notes)

    async def all_of():
        return await asyncio.gather(go(True), go(False), go(False, held=False))
    (answered, a), (silent, b), (other, c) = asyncio.run(all_of())
    assert 0.2 < answered < 0.9 and 1 < silent < 1.6 and other == 0 and a == b == c == 0
