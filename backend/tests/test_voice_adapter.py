from __future__ import annotations

"""
Server-side Gemini Live voice adapter tests (Issue #8 contract §5).

TRUTHFULNESS BOUNDARY: the Live connection is an injected fake — these tests
prove the ADAPTER CONTRACT (offline honesty, audio forwarding, tool calls
through the allowlisted registry, ACK gating before send_tool_response,
cleanup), NOT live Gemini calls.
"""

import asyncio
import json
from types import SimpleNamespace
from uuid import uuid4

from fastapi.testclient import TestClient


class _FakeLiveSession:
    """Fake client.aio.live.connect() result: yields scripted server messages."""

    def __init__(self, messages: list):
        self._messages = messages
        self.sent_audio: list[bytes] = []
        self.tool_responses: list[list[dict]] = []
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.closed = True
        return False

    def receive(self):
        # Matches the real google-genai live session surface, which returns an
        # async iterator from receive().
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._messages:
            return self._messages.pop(0)
        await asyncio.sleep(0.03)
        raise StopAsyncIteration

    async def send(self, input):
        self.sent_audio.append(input.data)

    async def send_tool_response(self, function_responses):
        self.tool_responses.append(function_responses)

    async def cancel(self):
        pass


def _tool_call_message():
    return SimpleNamespace(
        data=b"fake-pcm-bytes",
        server_content=None,
        tool_call=SimpleNamespace(
            function_calls=[
                SimpleNamespace(name="set_playback", args={"state": "paused"}, id="fc-1"),
            ]
        ),
        turn_complete=False,
    )


def _install_key(monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-for-adapter-contract")
    get_settings.cache_clear()


def _make_fake_factory(fake: _FakeLiveSession):
    async def factory():
        return fake

    return factory


def test_voice_offline_when_unconfigured(client, monkeypatch):
    import os

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    from app.config import get_settings

    get_settings.cache_clear()
    case = client.post("/api/cases", json={"title": "Voice Offline"}).json()
    with client.websocket_connect(f"/ws/cases/{case['id']}/voice") as ws:
        ws.send_json({"type": "start", "session_id": "s1"})
        status = ws.receive_json()
        assert status["type"] == "status"
        assert status["adapter_status"] == "offline_unconfigured"
        assert "typed tool dock" in status["message"]
        assert "search_evidence" in status["allowlisted_tools"]


def test_voice_tool_call_gated_on_browser_ack(client, monkeypatch):
    """A model tool call executes through the allowlisted registry, then the
    adapter WAITS for the browser's verified ACK before send_tool_response —
    and the response carries the ACTUAL outcome."""
    _install_key(monkeypatch)
    fake = _FakeLiveSession([_tool_call_message()])
    case = client.post("/api/cases", json={"title": "Voice ACK Gate"}).json()

    from app.main import create_app

    app = client.app

    from app.services import live_voice as lv

    original_init = lv.LiveVoiceSession.__init__

    def patched_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._live_connect = _make_fake_factory(fake)

    monkeypatch.setattr(lv.LiveVoiceSession, "__init__", patched_init)

    with client.websocket_connect(f"/ws/cases/{case['id']}/voice") as ws:
        ws.send_json({"type": "start", "session_id": "s1"})
        status = ws.receive_json()
        assert status["adapter_status"] == "connected", f"status: {status}"

        # Scripted audio chunk from the model is forwarded to the browser
        audio = ws.receive_json()
        assert audio["type"] == "audio", f"expected audio, got: {audio}"
        assert audio["mime_type"].startswith("audio/pcm")

        # Registry accepted the tool call; adapter now demands browser ACK
        ack_req = ws.receive_json()
        assert ack_req["type"] == "tool_ack_required"
        request_id = ack_req["request_id"]

        # Browser ACKs with the ACTUAL verified outcome
        ws.send_json({
            "type": "ack",
            "request_id": request_id,
            "outcome": "applied",
            "actual": {"playback_status": "ready"},
        })

        tool_result = ws.receive_json()
        assert tool_result["type"] == "tool_result"
        assert tool_result["ok"] is True
        assert tool_result["actual"]["playback_status"] == "ready"

        # THEN the model receives the tool response for its own call id
        assert fake.tool_responses, "send_tool_response must be called after ACK"
        response = fake.tool_responses[0][0]
        assert response["id"] == "fc-1"
        assert response["response"]["ok"] is True
        assert response["response"]["actual"]["playback_status"] == "ready"

        ws.send_json({"type": "stop"})
        closing = ws.receive_json()
        assert closing["adapter_status"] == "closed"


def test_voice_ack_timeout_reports_failure_to_model(client, monkeypatch):
    """If the browser never verifies the action, the model is told it FAILED —
    never an assumed success."""
    _install_key(monkeypatch)
    fake = _FakeLiveSession([_tool_call_message()])
    case = client.post("/api/cases", json={"title": "Voice ACK Timeout"}).json()

    from app.services import live_voice as lv

    original_init = lv.LiveVoiceSession.__init__

    def patched_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._live_connect = _make_fake_factory(fake)
        self.ack_timeout_seconds = 0.2

    monkeypatch.setattr(lv.LiveVoiceSession, "__init__", patched_init)

    with client.websocket_connect(f"/ws/cases/{case['id']}/voice") as ws:
        ws.send_json({"type": "start", "session_id": "s1"})
        status = ws.receive_json()
        assert status["adapter_status"] == "connected"
        ws.receive_json()  # audio
        ws.receive_json()  # tool_ack_required — deliberately never acked
        # wait for the timeout-driven tool_result
        import time

        deadline = time.time() + 3
        tool_result = None
        while time.time() < deadline:
            try:
                msg = ws.receive_json()
            except Exception:
                break
            if msg.get("type") == "tool_result":
                tool_result = msg
                break
        assert tool_result is not None and tool_result["ok"] is False
        assert fake.tool_responses
        assert fake.tool_responses[0][0]["response"]["ok"] is False


def test_voice_rejects_unknown_case(client):
    resp_ws = client.websocket_connect(f"/ws/cases/{uuid4()}/voice")
    with resp_ws as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
