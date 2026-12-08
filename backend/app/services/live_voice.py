from __future__ import annotations

"""
Server-side Gemini Live audio adapter (Issue #8 contract §5, PR #30 review P0).

One per-case, per-browser bidirectional audio/tool session:
  - Browser streams 16kHz mono PCM chunks (push-to-talk; AudioWorklet).
  - The Live session streams audio back and may issue TOOL CALLS.
  - Tool calls execute through the SAME allowlisted ToolRegistry the typed
    dock uses — never arbitrary tool names. After the registry returns a
    client_action, the adapter WAITS for the browser's verified ACK
    (actual playhead / playback state / geometry selection / persisted
    capture) before sending the tool response to the model. Dispatch alone
    is never reported as success.
  - Explicit send_tool_response with the provider's function-call id.
  - Cancellation, bounded queues and full cleanup on disconnect.

Truthfulness: when no Gemini API key is configured the adapter reports
`offline_unconfigured` — it does not fake audio or tool traffic.
"""

import asyncio
import base64
import json
import uuid
from typing import Any, Callable

from app.config import get_settings
from app.services.session_tools import ToolRegistry, ToolRequest

SYSTEM_INSTRUCTION = (
    "You are Sutryn, a simulation-only surgical training assistant. You can "
    "search indexed evidence, seek recordings, control playback, focus "
    "reference anatomy, capture frames, read context, and open review "
    "records — ONLY through the provided tools. Reference findings honestly "
    "with their provenance (live_model, deterministic, human, qa_fixture). "
    "Never present QA fixtures as live observations. Never give clinical "
    "advice; this is an educational simulation workspace."
)

# Typed function declarations for the allowlisted tools. Names are fixed
# here; the model can never invent an unlisted tool.
TOOL_DECLARATIONS: list[dict[str, Any]] = [
    {"name": "search_evidence", "description": "Search case-scoped evidence index.", "parameters": {"type": "object", "properties": {"query": {"type": "string"}, "mode": {"type": "string", "enum": ["multimodal", "visual", "spoken"]}}, "required": ["query"]}},
    {"name": "open_citation", "description": "Open a stored observation citation.", "parameters": {"type": "object", "properties": {"observation_id": {"type": "string"}}, "required": ["observation_id"]}},
    {"name": "set_playback", "description": "Play or pause the source recording.", "parameters": {"type": "object", "properties": {"state": {"type": "string", "enum": ["paused", "playing"]}}, "required": ["state"]}},
    {"name": "seek_source", "description": "Seek the recording to a timestamp.", "parameters": {"type": "object", "properties": {"asset_id": {"type": "string"}, "at_ms": {"type": "integer"}}, "required": ["asset_id", "at_ms"]}},
    {"name": "open_reference_anatomy", "description": "Open the reference anatomy viewer.", "parameters": {"type": "object", "properties": {}}},
    {"name": "focus_structure", "description": "Focus a structure in the anatomy viewer.", "parameters": {"type": "object", "properties": {"structure_id": {"type": "string"}}, "required": ["structure_id"]}},
    {"name": "capture_source_frame", "description": "Request a source frame capture (requires explicit user confirmation in the UI).", "parameters": {"type": "object", "properties": {"asset_id": {"type": "string"}, "at_ms": {"type": "integer"}}, "required": ["asset_id", "at_ms"]}},
    {"name": "get_context", "description": "Read the procedural context state at a playhead.", "parameters": {"type": "object", "properties": {"asset_id": {"type": "string"}, "at_ms": {"type": "integer"}}, "required": ["asset_id", "at_ms"]}},
    {"name": "get_session_report", "description": "Open the session report records.", "parameters": {"type": "object", "properties": {}}},
]


class LiveVoiceError(RuntimeError):
    pass


class LiveVoiceSession:
    """One bidirectional Gemini Live audio/tool session for one browser tab."""

    def __init__(
        self,
        case_id: uuid.UUID,
        session_id: str,
        db_session_factory: Callable[[], Any],
        send_json: Callable[[dict], Any],
        live_connect: Callable[[], Any] | None = None,
        ack_timeout_seconds: float = 10.0,
    ):
        self.case_id = case_id
        self.session_id = session_id
        self._db_session_factory = db_session_factory
        self._send_json = send_json
        self._live_connect = live_connect  # injected for tests; default = real SDK
        self.ack_timeout_seconds = ack_timeout_seconds
        self._session: Any = None
        self._live_cm: Any = None  # retained async context manager from connect
        self._receive_task: asyncio.Task | None = None
        self._pending_acks: dict[str, asyncio.Future] = {}

    # -- lifecycle ---------------------------------------------------------

    def is_configured(self) -> bool:
        return bool(get_settings().gemini_api_key.strip())

    async def start(self) -> None:
        if self._session is not None:
            return
        if not self.is_configured():
            raise LiveVoiceError("GEMINI_API_KEY not configured — voice adapter offline.")

        if self._live_connect is not None:
            self._session = await self._live_connect()
        else:
            self._session = await self._connect_live()

        self._receive_task = asyncio.create_task(self._receive_loop())


    async def _connect_live(self) -> Any:
        """Real google-genai Live connection (only when credentials exist)."""
        from google import genai as genai_sdk
        from google.genai import types as genai_types

        settings = get_settings()
        client = genai_sdk.Client(api_key=settings.gemini_api_key)
        config = genai_types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            system_instruction=SYSTEM_INSTRUCTION,
            tools=[genai_types.Tool(function_declarations=self._sdk_tool_declarations())],
        )
        connect = client.aio.live.connect(
            model=settings.gemini_live_model,
            config=config,
        )
        # Enter here but RETAIN the manager on the instance for symmetric
        # __aexit__ in close() — never discard the context manager.
        self._live_cm = connect
        return await connect.__aenter__()

    @staticmethod
    def _sdk_tool_declarations() -> list[Any]:
        from google.genai import types as genai_types

        return [genai_types.FunctionDeclaration(**decl) for decl in TOOL_DECLARATIONS]

    async def close(self) -> None:
        # 1. Stop receiving and await task shutdown (no orphaned loops).
        if self._receive_task is not None:
            self._receive_task.cancel()
            try:
                await self._receive_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
            self._receive_task = None
        # 2. Fail any pending ACK waiters so nothing hangs.
        for future in self._pending_acks.values():
            if not future.done():
                future.set_result({"ok": False, "error": "session closed"})
        self._pending_acks.clear()
        # 3. Exit the retained connect context manager (official cleanup), or
        # close an injected fake directly.
        if self._live_cm is not None:
            try:
                await self._live_cm.__aexit__(None, None, None)
            except Exception:
                pass
            self._live_cm = None
        if self._session is not None:
            close = getattr(self._session, "close", None)
            if close is not None:
                try:
                    await close()
                except Exception:
                    pass
            self._session = None

    # -- browser -> model ---------------------------------------------------

    async def send_audio_chunk(self, pcm16_b64: str) -> None:
        if self._session is None:
            return
        data = base64.b64decode(pcm16_b64)
        await self._send_live_audio(data)

    async def _send_live_audio(self, data: bytes) -> None:
        # Official documented realtime audio input method. Fakes in tests may
        # only implement send(); the capability is probed at call time.
        send_realtime = getattr(self._session, "send_realtime_input", None)
        if send_realtime is not None:
            from google.genai import types as genai_types

            await send_realtime(audio=genai_types.Blob(data=data, mime_type="audio/pcm;rate=16000"))
        else:
            from google.genai import types as genai_types

            await self._session.send(input=genai_types.Blob(data=data, mime_type="audio/pcm;rate=16000"))

    async def end_audio_stream(self) -> None:
        """Push-to-talk released: signal end-of-audio per the documented VAD
        configuration so the model finalizes the turn."""
        if self._session is None:
            return
        send_realtime = getattr(self._session, "send_realtime_input", None)
        if send_realtime is None:
            return
        try:
            await send_realtime(audio_stream_end=True)
        except TypeError:
            # SDK versions without the audio_stream_end parameter: nothing to
            # signal — VAD handles turn end from silence.
            pass

    async def cancel_turn(self) -> None:
        """Interrupt the current model turn (barge-in / push-to-talk cancel)."""
        if self._session is None:
            return
        interrupt = getattr(self._session, "interrupt", None) or getattr(self._session, "cancel", None)
        if interrupt is not None:
            try:
                await interrupt()
            except Exception:
                pass

    # -- model -> browser ---------------------------------------------------

    async def _receive_loop(self) -> None:
        # Official SDK/cookbook pattern (Get_started_LiveAPI.py): receive()
        # ends when a TURN completes — wrap it in an outer loop so second and
        # subsequent conversational turns keep flowing.
        try:
            while True:
                async for message in self._session.receive():
                    await self._handle_server_message(message)
                # turn ended — keep listening for the next user turn
        except asyncio.CancelledError:
            raise
        except Exception as e:
            await self._emit({"type": "error", "message": f"Live session error: {e}"})

    async def _handle_server_message(self, message: Any) -> None:
        # Audio chunks (base64 PCM out to the browser)
        data_part = getattr(message, "data", None)
        if data_part:
            await self._emit({
                "type": "audio",
                "mime_type": "audio/pcm;rate=24000",
                "data_b64": base64.b64encode(data_part).decode("ascii"),
            })
        # Text transcript parts, when the model provides them
        server_content = getattr(message, "server_content", None)
        if server_content is not None:
            model_turn = getattr(server_content, "model_turn", None)
            if model_turn:
                for part in model_turn:
                    text = getattr(part, "text", None)
                    if text:
                        await self._emit({"type": "transcript", "text": text})
            interrupted = getattr(server_content, "interrupted", None)
            if interrupted:
                await self._emit({"type": "turn_interrupted"})
        # Tool calls -> registry -> verified ACK -> send_tool_response
        tool_call = getattr(message, "tool_call", None)
        if tool_call is not None:
            await self._handle_tool_call(tool_call)
        if getattr(message, "turn_complete", False):
            await self._emit({"type": "turn_complete"})

    async def _handle_tool_call(self, tool_call: Any) -> None:
        function_calls = getattr(tool_call, "function_calls", None) or []
        responses: list[dict[str, Any]] = []
        for fc in function_calls:
            name = getattr(fc, "name", "")
            args = dict(getattr(fc, "args", {}) or {})
            fc_id = getattr(fc, "id", "") or str(uuid.uuid4())
            request_id = f"live-{uuid.uuid4()}"
            # The DB session is scoped to the registry call ONLY — never held
            # across the browser-ACK wait (bounded queues / no lock pinning).
            try:
                with self._db_session_factory() as db:
                    from app.services.tool_ledger import record_dispatch

                    record_dispatch(
                        db,
                        case_id=self.case_id,
                        request_id=request_id,
                        session_id=self.session_id,
                        tool_name=name,
                        params=args,
                    )
                    registry = ToolRegistry(case_id=self.case_id, session_id=self.session_id)
                    result = registry.execute(
                        ToolRequest(
                            tool_name=name,
                            case_id=self.case_id,
                            asset_id=None,
                            session_id=self.session_id,
                            request_id=request_id,
                            params=args,
                        ),
                        db,
                    )
            except Exception as exc:
                responses.append({"id": fc_id, "response": {"ok": False, "error": str(exc)}})
                await self._emit({"type": "tool_result", "tool": name, "ok": False, "error": str(exc)})
                continue

            # Registry raises HTTPException on unknown tool/replay; convert
            if result.client_action:
                # Wait for the browser's VERIFIED outcome before telling
                # the model anything succeeded.
                outcome = await self._wait_for_browser_ack(request_id, result.client_action)
                if outcome.get("ok"):
                    responses.append({
                        "id": fc_id,
                        "response": {
                            "ok": True,
                            "status": result.status,
                            "message": result.message,
                            "actual": outcome.get("actual", {}),
                        },
                    })
                    await self._emit({
                        "type": "tool_result",
                        "tool": name,
                        "ok": True,
                        "actual": outcome.get("actual", {}),
                        "request_id": request_id,
                        "client_action": result.client_action,
                    })
                else:
                    responses.append({
                        "id": fc_id,
                        "response": {"ok": False, "status": result.status, "error": outcome.get("error", "not applied")},
                    })
                    await self._emit({
                        "type": "tool_result",
                        "tool": name,
                        "ok": False,
                        "error": outcome.get("error", "not applied"),
                        "request_id": request_id,
                        "client_action": result.client_action,
                    })
            else:
                responses.append({
                    "id": fc_id,
                    "response": {"ok": result.status == "ok", "status": result.status, "message": result.message, "data": result.data},
                })
                await self._emit({
                    "type": "tool_result",
                    "tool": name,
                    "ok": result.status == "ok",
                    "status": result.status,
                    "message": result.message,
                })
        send_tool_response = getattr(self._session, "send_tool_response", None)
        if send_tool_response is not None:
            await send_tool_response(function_responses=responses)

    # -- browser ACK coordination -------------------------------------------

    async def _wait_for_browser_ack(self, request_id: str, client_action: dict | None = None) -> dict:
        future: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending_acks[request_id] = future
        await self._emit({
            "type": "tool_ack_required",
            "request_id": request_id,
            "client_action": client_action or {},
        })
        try:
            return await asyncio.wait_for(future, timeout=self.ack_timeout_seconds)
        except asyncio.TimeoutError:
            # The model is told the action failed; record that in the ledger
            # so a late human ACK cannot become a recorded success.
            try:
                with self._db_session_factory() as db:
                    from app.services.tool_ledger import record_ack

                    record_ack(
                        db,
                        case_id=self.case_id,
                        request_id=request_id,
                        outcome="failed",
                        actual={},
                        error_message="Browser ACK timeout — action not verified",
                    )
            except Exception:
                pass
            return {"ok": False, "error": "Browser ACK timeout — action not verified"}
        finally:
            self._pending_acks.pop(request_id, None)

    def resolve_ack(self, request_id: str, outcome: dict) -> bool:
        """Record the verified outcome in the durable ledger AND release the
        waiting tool handler. Voice actions live in the same audit trail as
        typed ones. A late ACK after the wait already timed out resolves
        nothing and records no success."""
        future = self._pending_acks.get(request_id)
        if future is None or future.done():
            return False  # expired/unknown — never resolve, never record
        with self._db_session_factory() as db:
            from app.services.tool_ledger import record_ack

            record_ack(
                db,
                case_id=self.case_id,
                request_id=request_id,
                outcome="applied" if outcome.get("ok") else "failed",
                actual=outcome.get("actual") or {},
                error_message=outcome.get("error"),
            )
        future.set_result(outcome)
        return True

    async def _emit(self, payload: dict) -> None:
        result = self._send_json(payload)
        if asyncio.iscoroutine(result):
            await result
