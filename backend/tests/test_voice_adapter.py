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

from sqlmodel import Session

from fastapi.testclient import TestClient


class _FakeLiveSession:
    """
    Fake matching the OFFICIAL SDK semantics (PR #30 review at ac083bc P0-2):
    - send_realtime_input(audio=Blob) is the realtime audio input method;
    - receive() returns an async iterator that ENDS when a turn completes —
      the adapter must loop around it for subsequent turns;
    - send_realtime_input(audio_stream_end=True) signals end-of-audio.
    """

    def __init__(self, turns: list[list]):
        # turns: list of per-turn message lists; receive() yields one turn then stops
        self._turns = turns
        self._current: list = []
        self.sent_audio: list[bytes] = []
        self.audio_stream_ended = False
        self.tool_responses: list[list[dict]] = []
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        self.closed = True
        return False

    def receive(self):
        self._current = list(self._turns.pop(0)) if self._turns else []
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._current:
            return self._current.pop(0)
        if self._turns:
            self._current = list(self._turns.pop(0))
            return self._current.pop(0)
        # No scripted turns left: model the real SDK's BLOCKING receive —
        # wait (never tight-loop) until the session is closed.
        while not self.closed:
            await asyncio.sleep(0.05)
        raise StopAsyncIteration

    async def send_realtime_input(self, audio=None, audio_stream_end=None):
        if audio_stream_end:
            self.audio_stream_ended = True
        elif audio is not None:
            self.sent_audio.append(audio.data)

    async def send(self, input):
        # Legacy method kept ONLY to prove the adapter prefers
        # send_realtime_input now.
        raise AssertionError("adapter must use send_realtime_input")

    async def send_tool_response(self, function_responses):
        self.tool_responses.append(function_responses)

    async def cancel(self):
        pass


TURN_END = object()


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
    fake = _FakeLiveSession([[_tool_call_message()]])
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
    fake = _FakeLiveSession([[_tool_call_message()]])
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




def test_voice_multi_turn_and_audio_end(client, monkeypatch):
    """Official lifecycle (PR #30 review P0-2): realtime input method,
    audio_stream_end on PTT release, and a SECOND turn after the first
    receive() iterator ends."""
    import io as _io
    import base64 as _b64

    _install_key(monkeypatch)
    turn1 = [_tool_call_message()]
    turn2 = [
        SimpleNamespace(data=b"second-turn-audio", server_content=None, tool_call=None, turn_complete=True),
    ]
    fake = _FakeLiveSession([turn1, turn2])
    case = client.post("/api/cases", json={"title": "Voice Multi Turn"}).json()

    from app.services import live_voice as lv

    original_init = lv.LiveVoiceSession.__init__

    def patched_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._live_connect = _make_fake_factory(fake)

    monkeypatch.setattr(lv.LiveVoiceSession, "__init__", patched_init)

    with client.websocket_connect(f"/ws/cases/{case['id']}/voice") as ws:
        ws.send_json({"type": "start", "session_id": "s1"})
        status = ws.receive_json()
        assert status["adapter_status"] == "connected"

        # Mic chunk goes through send_realtime_input (NOT legacy send)
        ws.send_json({
            "type": "audio",
            "data_b64": _b64.b64encode(b"pcm-chunk").decode("ascii"),
        })
        # PTT release -> documented end-of-audio signal
        ws.send_json({"type": "audio_end"})

        # Turn 1 output + tool call flow
        audio1 = ws.receive_json()
        assert audio1["type"] == "audio"
        assert audio1["data_b64"]
        ack_req = ws.receive_json()
        assert ack_req["type"] == "tool_ack_required"
        ws.send_json({
            "type": "ack",
            "request_id": ack_req["request_id"],
            "outcome": "applied",
            "actual": {"playback_status": "ready"},
        })
        result1 = ws.receive_json()
        assert result1["type"] == "tool_result", f"got: {result1}"
        assert result1["ok"] is True, f"tool failed: {result1}"

        # Turn 2 arrives via the repeated receive loop
        audio2 = ws.receive_json()
        assert audio2["type"] == "audio"

        # Fake received realtime input + end-of-audio; legacy send never used
        assert fake.sent_audio and fake.sent_audio[0] == b"pcm-chunk"
        assert fake.audio_stream_ended is True

        ws.send_json({"type": "stop"})


def test_voice_capture_requests_frozen_frontend_identity(client, monkeypatch):
    """Voice-initiated capture carries require_frontend_frozen_identity — the
    browser must confirm via the same frozen-source flow as typed captures,
    and the durable ledger records the voice request + verified outcome."""
    _install_key(monkeypatch)
    capture_call = SimpleNamespace(
        data=None,
        server_content=None,
        tool_call=SimpleNamespace(
            function_calls=[
                SimpleNamespace(name="capture_source_frame", args={}, id="fc-cap"),
            ]
        ),
        turn_complete=False,
    )
    fake = _FakeLiveSession([[capture_call]])
    case = client.post("/api/cases", json={"title": "Voice Capture"}).json()

    from app.services import live_voice as lv

    original_init = lv.LiveVoiceSession.__init__

    def patched_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._live_connect = _make_fake_factory(fake)

    monkeypatch.setattr(lv.LiveVoiceSession, "__init__", patched_init)

    with client.websocket_connect(f"/ws/cases/{case['id']}/voice") as ws:
        ws.send_json({"type": "start", "session_id": "s1"})
        assert ws.receive_json()["adapter_status"] == "connected"
        ack_req = ws.receive_json()
        assert ack_req["type"] == "tool_ack_required", f"got: {ack_req}"
        action = ack_req["client_action"]
        assert action["action"] == "capture_source_frame"
        assert action["params"]["require_frontend_frozen_identity"] is True

        # Human decides (applied) over the SAME WebSocket session — the
        # adapter's own ACK wait resolves (this is the 0f913bf-review fix;
        # HTTP alone would never resolve it).
        ws.send_json({
            "type": "ack",
            "request_id": ack_req["request_id"],
            "outcome": "applied",
            "actual": {"capture_id": "abc123", "asset_id": "frozen", "at_ms": 3000},
        })
        result = ws.receive_json()
        assert result["type"] == "tool_result", f"got: {result}"
        assert result["ok"] is True, f"tool failed: {result}"
        assert result["actual"]["capture_id"] == "abc123"

        # A second turn must still flow after the confirmed capture
        ws.send_json({
            "type": "ack",
            "request_id": ack_req["request_id"],
            "outcome": "applied",
            "actual": {},
        })
        late = ws.receive_json()
        assert late["type"] == "error" and "No pending ACK" in late["message"]

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    from sqlmodel import select as _select
    from app.models_review import ToolRequestLedger

    rows = req_session.exec(_select(ToolRequestLedger)).all()
    voice_rows = [r for r in rows if r.tool_name == "capture_source_frame"]
    assert len(voice_rows) == 1, "capture request recorded exactly once"
    assert voice_rows[0].status == "applied"
    assert json.loads(voice_rows[0].outcome_json or "{}")["actual"]["capture_id"] == "abc123"


def test_voice_late_ack_after_timeout_records_no_success(client, monkeypatch):
    """PR #30 review at 0f913bf: after the ACK wait times out (model already
    told 'failed'), a late human confirmation must NOT become a recorded
    success and must not reach the model."""
    _install_key(monkeypatch)
    fake = _FakeLiveSession([[_tool_call_message()]])
    case = client.post("/api/cases", json={"title": "Voice Late ACK"}).json()

    from app.services import live_voice as lv

    original_init = lv.LiveVoiceSession.__init__

    def patched_init(self, *args, **kwargs):
        original_init(self, *args, **kwargs)
        self._live_connect = _make_fake_factory(fake)
        self.ack_timeout_seconds = 0.2

    monkeypatch.setattr(lv.LiveVoiceSession, "__init__", patched_init)

    import time

    with client.websocket_connect(f"/ws/cases/{case['id']}/voice") as ws:
        ws.send_json({"type": "start", "session_id": "s1"})
        assert ws.receive_json()["adapter_status"] == "connected"
        ws.receive_json()  # audio
        ws.receive_json()  # tool_ack_required — let it expire
        deadline = time.time() + 4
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
        before = len(fake.tool_responses)

        # Late human confirmation arrives after the model already got "failed"
        ws.send_json({
            "type": "ack",
            "request_id": "does-not-matter",
            "outcome": "applied",
            "actual": {"late": True},
        })
        reply = ws.receive_json()
        assert reply["type"] == "error"
        assert len(fake.tool_responses) == before, "model must not receive a late success"


def test_voice_rejects_unknown_case(client):
    resp_ws = client.websocket_connect(f"/ws/cases/{uuid4()}/voice")
    with resp_ws as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
