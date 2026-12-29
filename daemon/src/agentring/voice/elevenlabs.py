"""ElevenLabs Agents over WebSocket as a RealtimeBackend.

Protocol: https://elevenlabs.io/docs/eleven-agents/api-reference/eleven-agents/websocket.
Tools and audio formats belong to an agent stored in the user's ElevenLabs account, so the
first call creates a private one and remembers its id in `state_file`; it is made again only
when those settings change. The instructions are sent with each call.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import websockets

from .backend import AudioOut, Event, Interrupted, ToolCalls, ToolResult, Transcript, TurnComplete
from .phonic import untrusted_note
from .tools import Tool, ToolCall

log = logging.getLogger("agentring.voice.elevenlabs")

API = "https://api.elevenlabs.io"
DEFAULT_MODEL = "claude-haiku-5-5"  # the model that talks; ElevenLabs runs and bills it
DEFAULT_TTS = "eleven_v4_turbo"
MAX_CALL_S = 1200
AGENT_NAME = "Alzengebari phone"
_KEEP = ("type", "description", "enum", "properties", "required", "items")


class ElevenLabsError(RuntimeError):
    pass


def tool_schema(schema: dict[str, Any], name: str = "") -> dict[str, Any]:
    """The part of JSON Schema that ElevenLabs takes. Every leaf needs a description."""
    out = {k: v for k, v in schema.items() if k in _KEEP}
    if out.get("type") == "object" or "properties" in out:
        out["type"] = "object"
        out["properties"] = {k: tool_schema(v, k) for k, v in (out.get("properties") or {}).items()}
        out.setdefault("required", [])
    elif isinstance(out.get("items"), dict):
        out["items"] = tool_schema(out["items"], name)
    else:
        out.setdefault("description", name)
    return out


class ElevenLabs:
    input_rate = 16_000
    output_rate = 24_000
    max_session_s = MAX_CALL_S

    def __init__(self, api_key: str, *, state_file: str | Path, model: str = DEFAULT_MODEL, voice: str | None = None,
                 language: str | None = None, tts_model: str = DEFAULT_TTS, api: str = API,
                 http: httpx.AsyncBaseTransport | None = None):
        if not api_key:
            raise ValueError("ElevenLabs needs an API key (ELEVENLABS_API_KEY)")
        self.api_key, self.state_file, self.model, self.voice = api_key, Path(state_file), model, voice
        self.language = (language or "en").split("-")[0].lower()
        self.tts_model, self.api, self._transport = tts_model, api, http
        self._ws: Any = None
        self._cut = -1  # audio up to this event was interrupted

    # ------------------------------------------------------------ the stored agent

    def tool_configs(self, tools: list[Tool]) -> list[dict[str, Any]]:
        return [{"type": "client", "name": t.name, "description": t.description, "expects_response": True,
                 "response_timeout_secs": 120, "parameters": tool_schema(t.parameters)} for t in tools]

    def agent_config(self, tool_ids: list[str]) -> dict[str, Any]:
        tts = {"model_id": self.tts_model, "agent_output_audio_format": f"pcm_{self.output_rate}"}
        if self.voice:
            tts["voice_id"] = self.voice
        return {
            "name": AGENT_NAME,
            "conversation_config": {
                "asr": {"user_input_audio_format": f"pcm_{self.input_rate}"},
                "tts": tts,
                "turn": {"turn_timeout": 20},
                "conversation": {"max_duration_seconds": MAX_CALL_S, "client_events": [
                    "conversation_initiation_metadata", "ping", "audio", "interruption", "user_transcript",
                    "agent_response", "client_tool_call"]},
                "agent": {"first_message": "", "language": self.language, "prompt": {
                    "prompt": "You are a personal assistant on a phone call.", "llm": self.model, "tool_ids": tool_ids}},
            },
            "platform_settings": {
                "auth": {"enable_auth": True},  # only this API key can start a conversation
                "privacy": {"record_voice": False, "retention_days": 1},
                "overrides": {"conversation_config_override": {"agent": {"prompt": {"prompt": True}}}},
            },
        }

    async def _request(self, http: httpx.AsyncClient, method: str, path: str, **kw: Any) -> dict[str, Any]:
        try:
            r = await http.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise ElevenLabsError(f"cannot reach ElevenLabs: {type(e).__name__}") from e
        if r.status_code >= 400:
            raise ElevenLabsError(f"ElevenLabs {method} {path}: HTTP {r.status_code} {r.text[:300]}")
        return r.json() if r.content else {}

    async def ensure_agent(self, http: httpx.AsyncClient, tools: list[Tool]) -> str:
        configs = self.tool_configs(tools)
        want = hashlib.sha256(json.dumps([configs, self.agent_config([]), self.api_key], sort_keys=True).encode()).hexdigest()
        try:
            state = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            state = {}
        if state.get("config") == want:
            return state["agent_id"]
        ids = [(await self._request(http, "POST", "/v1/convai/tools", json={"tool_config": c}))["id"] for c in configs]
        agent = (await self._request(http, "POST", "/v1/convai/agents/create", json=self.agent_config(ids)))["agent_id"]
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({"config": want, "agent_id": agent, "tool_ids": ids}), encoding="utf-8")
        os.replace(tmp, self.state_file)
        # Only what this file says we made before; anything else in the account is the user's.
        old = [f"/v1/convai/agents/{state['agent_id']}"] if state.get("agent_id") else []
        for path in old + [f"/v1/convai/tools/{t}" for t in state.get("tool_ids", [])]:
            try:
                await self._request(http, "DELETE", path)
            except ElevenLabsError as e:
                log.warning("could not remove our previous agent: %s", e)
        return agent

    # ------------------------------------------------------------ RealtimeBackend

    async def connect(self, instructions: str, tools: list[Tool]) -> None:
        async with httpx.AsyncClient(base_url=self.api, headers={"xi-api-key": self.api_key}, timeout=20,
                                     transport=self._transport) as http:
            agent = await self.ensure_agent(http, tools)
            url = (await self._request(http, "GET", "/v1/convai/conversation/get-signed-url",
                                       params={"agent_id": agent}))["signed_url"]
        self._ws = await websockets.connect(url, max_size=None)
        # `{{name}}` is a template variable there; text that merely contains it must not break the call.
        await self._send({"type": "conversation_initiation_client_data", "conversation_config_override": {
            "agent": {"prompt": {"prompt": instructions.replace("{{", "{ {").replace("}}", "} }")}}}})
        while True:
            m = json.loads(await self._ws.recv())
            if m.get("type") == "conversation_initiation_metadata":
                break
            if m.get("type") == "client_error":
                raise ElevenLabsError(f"ElevenLabs setup failed: {json.dumps(m)[:300]}")
            await self._pong(m)
        meta = m["conversation_initiation_metadata_event"]
        got = (meta.get("user_input_audio_format"), meta.get("agent_output_audio_format"))
        if got != (f"pcm_{self.input_rate}", f"pcm_{self.output_rate}"):
            raise ElevenLabsError(f"ElevenLabs chose other audio formats: {got}")

    async def _send(self, m: dict[str, Any]) -> None:
        await self._ws.send(json.dumps(m))

    async def _pong(self, m: dict[str, Any]) -> None:
        if m.get("type") == "ping":
            await self._send({"type": "pong", "event_id": m["ping_event"]["event_id"]})

    async def send_audio(self, pcm: bytes) -> None:
        await self._send({"user_audio_chunk": base64.b64encode(pcm).decode()})

    async def send_text(self, text: str, *, respond: bool, trusted: bool = True) -> None:
        text = text if trusted else untrusted_note(text)
        await self._send({"type": "user_message" if respond else "contextual_update", "text": text})

    async def send_tool_results(self, results: list[ToolResult]) -> None:
        for r in results:
            await self._send({"type": "client_tool_result", "tool_call_id": r.call.id, "result": r.output,
                              "is_error": False})

    async def events(self) -> AsyncIterator[Event]:
        async for raw in self._ws:
            m = json.loads(raw)
            await self._pong(m)
            for ev in self.parse(m):
                yield ev

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()

    def parse(self, m: dict[str, Any]) -> list[Event]:
        t = m.get("type", "")
        if t == "audio":
            a = m["audio_event"]
            if a["event_id"] <= self._cut:
                return []
            out: list[Event] = [AudioOut(base64.b64decode(a["audio_base_64"]))] if a.get("audio_base_64") else []
            return [*out, TurnComplete()] if a.get("is_final") else out
        if t == "interruption":
            self._cut = max(self._cut, m["interruption_event"]["event_id"])
            return [Interrupted(), TurnComplete()]
        if t == "agent_response_complete":
            return [TurnComplete()]
        if t == "user_transcript":
            return [Transcript("user", m["user_transcription_event"]["user_transcript"].strip() + " ")]
        if t == "agent_response":
            return [Transcript("agent", m["agent_response_event"]["agent_response"].strip() + " ")]
        if t == "client_tool_call":
            c = m["client_tool_call"]
            return [ToolCalls([ToolCall(c["tool_call_id"], c["tool_name"], c.get("parameters") or {})])]
        if t in ("client_error", "guardrail_triggered"):
            log.warning("ElevenLabs %s: %s", t, json.dumps(m)[:300])
        return []
