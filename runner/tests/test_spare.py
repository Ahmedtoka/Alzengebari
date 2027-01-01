import asyncio
import json
import wave

import httpx
import pytest
from agentring.voice.backend import AudioOut, ToolCalls, ToolResult, Transcript
from agentring.voice.tools import ToolCall
from websockets.exceptions import ConnectionClosedError

from alzengebari_runner import files, spare, watch
from alzengebari_runner.phone import NotReady, Phone


class Engine:
    input_rate, output_rate = 16_000, 24_000

    def __init__(self, name, *, connects=True, says=(), drops=False, limit=60):
        self.name, self.connects, self.says, self.drops, self.max_session_s = name, connects, says, drops, limit
        self.got, self.up, self.gone = [], False, asyncio.Event()

    async def connect(self, instructions, tools):
        if not self.connects:
            raise RuntimeError("quota exceeded")
        self.up, self.start = True, (instructions, tools)

    async def _put(self, *what):
        if self.gone.is_set():
            raise ConnectionClosedError(None, None)
        self.got.append(what)

    async def send_audio(self, pcm):
        await self._put("audio", pcm)

    async def send_text(self, text, *, respond, trusted=True):
        await self._put("text", text, respond, trusted)

    async def send_tool_results(self, results):
        await self._put("results", results)

    async def events(self):
        for e in self.says:
            yield e
        await self.gone.wait()
        if self.drops:
            raise ConnectionClosedError(None, None)

    async def close(self):
        self.gone.set()


def test_the_second_voice_takes_a_call_the_first_cannot():
    async def go(connects):
        a, b, told = Engine("a", connects=connects, limit=1200), Engine("b", limit=900), []
        e = spare.Either(a, b, lambda: told.append(1))
        await e.connect("كن لطيف", ["tool"])
        await e.send_audio(b"x")
        await e.send_text("hi", respond=True)
        used, idle = (a, b) if connects else (b, a)
        assert used.start == ("كن لطيف", ["tool"]) and len(used.got) == 2 and not idle.got and not idle.up
        return e.max_session_s, len(told)
    assert asyncio.run(go(True)) == (1200, 0)
    assert asyncio.run(go(False)) == (900, 1)

    async def neither():
        with pytest.raises(RuntimeError):
            await spare.Either(Engine("a", connects=False), Engine("b", connects=False)).connect("", [])
    asyncio.run(neither())


@pytest.mark.parametrize("drops", [True, False])
def test_the_second_voice_carries_on_when_the_first_drops(drops):
    async def go():
        call, late = ToolCall("1", "run_task", {}), ToolCall("2", "call_back", {})
        a = Engine("a", drops=drops, says=[Transcript("user", "السعر "), Transcript("user", "كام؟"), ToolCalls([call])])
        b = Engine("b", says=[AudioOut(b"s"), ToolCalls([late])])
        e, seen = spare.Either(a, b), []
        await e.connect("i", [])

        async def listen():
            async for ev in e.events():
                seen.append(ev)
        t = asyncio.create_task(listen())
        await asyncio.sleep(0.02)
        assert not b.up
        a.gone.set()
        await e.send_audio(b"lost")  # not an error while it changes over
        await e.send_text("(note)", respond=False)
        await asyncio.sleep(0.05)
        assert "them: السعر كام؟" in b.got[0][1] and ("text", "(note)", False, True) in b.got
        await e.send_tool_results([ToolResult(call, "115 ألف")])
        await e.send_tool_results([ToolResult(late, "ok")])
        assert b.got[-2][0] == "text" and "115 ألف" in b.got[-2][1] and b.got[-2][3] is False
        assert b.got[-1][0] == "results"
        assert AudioOut(b"s") in seen
        await e.close()
        await asyncio.wait_for(t, 1)
    asyncio.run(go())


def test_hanging_up_does_not_start_the_second_voice_and_two_dead_voices_end_the_call():
    async def go(close):
        a, b = Engine("a"), Engine("b", connects=False)
        e = spare.Either(a, b)
        await e.connect("", [])

        async def listen():
            return [ev async for ev in e.events()]
        t = asyncio.create_task(listen())
        await asyncio.sleep(0.01)
        await e.close() if close else a.gone.set()
        await asyncio.wait_for(t, 1)
        return e.active is b
    assert asyncio.run(go(True)) is False and asyncio.run(go(False)) is True


def test_which_voice_is_used_depends_on_the_keys(tmp_path):
    from agentring.voice.elevenlabs import ElevenLabs
    from agentring.voice.gemini import GeminiLive

    def phone():
        return Phone(None, None, None, key_file=tmp_path / "e", state_file=tmp_path / "s", spare_file=tmp_path / "g")
    assert not phone().ready
    with pytest.raises(NotReady):
        phone()._voice_agent()
    (tmp_path / "g").write_text("G\n")
    b = phone()._voice_agent().backend()
    assert phone().ready and isinstance(b.on, GeminiLive) and b.on.model == spare.LIVE_MODEL and b.on.api_key == "G"
    (tmp_path / "e").write_text("E")
    b = phone()._voice_agent().backend()
    assert isinstance(b, spare.Either) and isinstance(b.active, ElevenLabs)
    b = Phone(None, None, None, key_file=tmp_path / "e", state_file=tmp_path / "s", spare_file=tmp_path / "g", gemini_first=True)._voice_agent().backend()
    assert isinstance(b.active.on, GeminiLive) and isinstance(b.second, ElevenLabs)
    (tmp_path / "g").unlink()
    assert isinstance(phone()._voice_agent().backend(), ElevenLabs)


def test_gemini_writes_out_what_elevenlabs_cannot(tmp_path, monkeypatch):
    p = Phone(None, None, None, key_file=tmp_path / "e", state_file=tmp_path / "s", spare_file=tmp_path / "g")
    (tmp_path / "e").write_text("E")

    def fails(*a):
        raise RuntimeError("HTTP 401")
    monkeypatch.setattr(files, "transcribe", fails)
    monkeypatch.setattr(spare, "write_out", lambda key, name, data, **k: f"{key} {name}")
    with pytest.raises(RuntimeError):
        p.hear("n.m4a", b"x")
    (tmp_path / "g").write_text("G")
    assert p.hear("n.m4a", b"x") == "G n.m4a"
    monkeypatch.setattr(files, "transcribe", lambda key, *a: key)
    assert p.hear("n.m4a", b"x") == "E"
    p.gemini_first = True
    assert p.hear("n.m4a", b"x") == "G n.m4a"
    monkeypatch.setattr(spare, "write_out", fails)
    assert p.hear("n.m4a", b"x") == "E"


def test_a_long_recording_is_written_out_in_parts(tmp_path, monkeypatch):
    monkeypatch.setattr(spare, "PART_S", 1)
    with wave.open(str(tmp_path / "m.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16_000)
        w.writeframes(b"\1\0" * 40_000)
    sent, reason = [], ["STOP"]

    def answer(req):
        assert req.headers["x-goog-api-key"] == "G" and "G" not in str(req.url).split("models")[0]
        sent.append(json.loads(req.content))
        return httpx.Response(200, json={"candidates": [{"finishReason": reason[0], "content": {"parts": [{"text": f"متكلم 1: {len(sent)}"}]}}]})
    got = spare.write_out_talk("G", tmp_path / "m.wav", transport=httpx.MockTransport(answer))
    assert len(sent) == 3 and "جزء 3 من 3" in got and got.endswith("متكلم 1: 3")
    assert sent[0]["contents"][0]["parts"][1]["inlineData"]["mimeType"] in ("audio/wav", "audio/x-wav")
    reason[0] = "MAX_TOKENS"  # never half a meeting as if it were whole
    with pytest.raises(RuntimeError):
        spare.write_out("G", "a.wav", b"x", transport=httpx.MockTransport(answer))


def test_the_credit_warning_says_what_happens_next(monkeypatch):
    real = httpx.AsyncClient
    monkeypatch.setattr(watch.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"character_count": 95, "character_limit": 100}))))
    assert "جيميناي" in asyncio.run(watch.voice(lambda: "E", lambda: "G")()) and "هتقف" in asyncio.run(watch.voice(lambda: "E")())


def test_a_call_outlives_the_engines_session(monkeypatch):
    monkeypatch.setattr(spare.Longer, "MARGIN_S", 58.8)
    monkeypatch.setattr(spare.Longer, "QUIET_S", 0.2)

    async def go():
        call = ToolCall("1", "run_task", {})
        made, used, seen = [], [], []

        def make():
            first = not made
            made.append(Engine(str(len(made)), connects=len(made) != 1, says=[Transcript("user", "السعر كام؟"), ToolCalls([call])] if first else [AudioOut(b"n")], limit=60))
            return made[-1]
        monkeypatch.setattr(spare.Longer, "life", None, raising=False)
        e = spare.Longer(make, lambda: used.append(1))
        assert e.max_session_s is None
        await e.connect("i", ["t"])

        async def listen():
            async for ev in e.events():
                seen.append(ev)
        t = asyncio.create_task(listen())
        for _ in range(60):
            await asyncio.sleep(0.05)
            if len(made) == 2:
                break
        assert e.on is made[0] and not made[0].gone.is_set()  # a renewal that fails leaves the call as it was
        e._until = 0
        for _ in range(60):
            await asyncio.sleep(0.05)
            if any(isinstance(x, AudioOut) for x in seen):
                break
        assert e.on is made[2] and made[0].gone.is_set() and made[2].start == ("i", ["t"]) and len(used) == 2
        assert "السعر كام؟" in made[2].got[0][1] and made[2].got[0][2] is False
        await e.send_tool_results([ToolResult(call, "مية")])
        assert made[2].got[-1][0] == "text" and "مية" in made[2].got[-1][1]
        await e.close()
        await asyncio.wait_for(t, 2)
    asyncio.run(go())


def test_a_drop_before_the_end_is_not_hidden():
    async def go():
        a = Engine("a", drops=True, limit=900)
        e = spare.Longer(lambda: a)
        await e.connect("", [])
        a.gone.set()
        with pytest.raises(ConnectionClosedError):
            async for _ in e.events():
                pass
    asyncio.run(go())


def test_free_calls_are_counted_and_their_end_is_explained():
    from test_runner import make, until

    async def go():
        r, relay, *_ = make()
        r.daily = 6
        assert r.voice_failed() == ""
        for _ in range(3):
            r.voice_used()
        await until(lambda: relay.sent)
        assert len(relay.sent) == 1 and "فاضل 4" in relay.sent[0]
        for _ in range(3):
            r.voice_used()
        assert "خلصت النهارده" in r.voice_failed() and r.status()["voice_used"] == 6
        r.journal.set("voice_day", "2020-01-01 9")
        assert r.status()["voice_used"] == 0
    asyncio.run(go())
