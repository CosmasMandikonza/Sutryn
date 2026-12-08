from __future__ import annotations

"""
Voice WebSocket endpoint (Issue #8 contract §5).

/ws/cases/{case_id}/voice — one live audio/tool session per browser tab.

Client messages (JSON):
  {"type": "start", "session_id": "..."}            -> connect Live adapter
  {"type": "audio", "data_b64": "<pcm16 16k mono>"} -> stream mic chunk
  {"type": "ack", "request_id": "...", "outcome": "applied"|"failed",
   "actual": {...}, "error_message": "..."}          -> verified ACK for a
                                                       client_action
  {"type": "cancel"}                                 -> interrupt current turn
  {"type": "stop"}                                   -> close session

Server messages: status / audio / transcript / tool_ack_required /
tool_result / turn_complete / turn_interrupted / error.

Honest offline behavior: without a configured GEMINI_API_KEY, "start"
returns adapter_status offline_unconfigured and no fake audio or tool
traffic is ever produced.
"""

import uuid

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlmodel import Session

from app.db import get_session
from app.services.live_voice import LiveVoiceError, LiveVoiceSession
from app.services.session_tools import ToolRegistry

router = APIRouter(tags=["voice"])


@router.websocket("/ws/cases/{case_id}/voice")
async def voice_socket(
    websocket: WebSocket,
    case_id: uuid.UUID,
    db: Session = Depends(get_session),
):
    await websocket.accept()

    # Validate the case up-front through the app's session dependency so the
    # adapter runs against the same DB configuration as every other endpoint.
    from app.models import Case

    if not db.get(Case, case_id):
        await websocket.send_json({"type": "error", "message": "Case not found"})
        await websocket.close(code=4404)
        return

    session: LiveVoiceSession | None = None

    async def send_json(payload: dict) -> None:
        await websocket.send_json(payload)

    def db_session_factory() -> Session:
        return Session(db.get_bind())

    try:
        while True:
            message = await websocket.receive_json()
            mtype = message.get("type")

            if mtype == "start":
                if session is not None:
                    await send_json({"type": "status", "adapter_status": "already_connected"})
                    continue
                voice = LiveVoiceSession(
                    case_id=case_id,
                    session_id=str(message.get("session_id") or uuid.uuid4()),
                    db_session_factory=db_session_factory,
                    send_json=send_json,
                )
                if not voice.is_configured():
                    await send_json({
                        "type": "status",
                        "adapter_status": "offline_unconfigured",
                        "message": (
                            "Voice adapter offline — GEMINI_API_KEY is not configured on this server. "
                            "The typed tool dock executes the same allowlisted tools and stays fully usable."
                        ),
                        "allowlisted_tools": sorted(ToolRegistry.ALLOWED_TOOLS),
                    })
                    continue
                try:
                    await voice.start()
                except LiveVoiceError as e:
                    await send_json({"type": "status", "adapter_status": "unavailable", "message": str(e)})
                    continue
                session = voice
                await send_json({
                    "type": "status",
                    "adapter_status": "connected",
                    "model": __import__("app.config", fromlist=["get_settings"]).get_settings().gemini_live_model,
                })

            elif mtype == "audio":
                if session is None:
                    await send_json({"type": "error", "message": "Session not started"})
                    continue
                await session.send_audio_chunk(str(message.get("data_b64") or ""))

            elif mtype == "ack":
                if session is None:
                    await send_json({"type": "error", "message": "Session not started"})
                    continue
                ok = session.resolve_ack(
                    str(message.get("request_id") or ""),
                    {
                        "ok": message.get("outcome") == "applied",
                        "actual": message.get("actual") or {},
                        "error": message.get("error_message"),
                    },
                )
                if not ok:
                    await send_json({"type": "error", "message": "No pending ACK for this request_id"})

            elif mtype == "audio_end":
                # Push-to-talk released — documented end-of-audio signal
                if session is not None:
                    await session.end_audio_stream()

            elif mtype == "cancel":
                if session is not None:
                    await session.cancel_turn()

            elif mtype == "stop":
                if session is not None:
                    await session.close()
                    session = None
                await send_json({"type": "status", "adapter_status": "closed"})

            else:
                await send_json({"type": "error", "message": f"Unknown message type {mtype!r}"})

    except WebSocketDisconnect:
        pass
    except Exception as e:  # pragma: no cover - transport-level safety net
        try:
            await websocket.send_json({"type": "error", "message": f"Voice socket error: {e}"})
        except Exception:
            pass
    finally:
        if session is not None:
            await session.close()
