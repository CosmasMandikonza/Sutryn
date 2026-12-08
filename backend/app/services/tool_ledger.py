from __future__ import annotations

"""
Durable case-bound tool request ledger (shared by the typed dock and the
Gemini Live voice adapter — Issue #8 §5, PR #30 review at ac083bc P0-2).

Every tool request — typed OR voice — is recorded before execution and its
ACK records the ACTUAL observed outcome. Replayed request ids are rejected
across restarts.
"""

import json
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from fastapi import HTTPException
from datetime import datetime, timedelta, timezone

from sqlmodel import Session, select

from app.models_review import ToolRequestLedger

# Default confirmation window for consequential client actions. After it
# lapses the model has been told the action failed; a late 'applied' ACK is
# recorded as EXPIRED, never as success.
DEFAULT_ACK_WINDOW_SECONDS = 30


def record_dispatch(
    session: Session,
    *,
    case_id: UUID,
    request_id: str,
    session_id: str,
    tool_name: str,
    params: dict[str, Any],
    asset_id: Optional[UUID] = None,
    ack_window_seconds: int = DEFAULT_ACK_WINDOW_SECONDS,
) -> ToolRequestLedger:
    existing = session.exec(
        select(ToolRequestLedger).where(
            ToolRequestLedger.case_id == case_id,
            ToolRequestLedger.request_id == request_id,
        )
    ).first()
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "REPLAYED_REQUEST_ID",
                "message": f"request_id {request_id} was already processed for this case.",
            },
        )
    entry = ToolRequestLedger(
        case_id=case_id,
        asset_id=asset_id,
        request_id=request_id,
        session_id=session_id,
        tool_name=tool_name,
        frozen_params_json=json.dumps(params, default=str),
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=ack_window_seconds),
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return entry


def record_ack(
    session: Session,
    *,
    case_id: UUID,
    request_id: str,
    outcome: str,
    actual: Optional[dict[str, Any]] = None,
    error_message: Optional[str] = None,
) -> ToolRequestLedger:
    entry = session.exec(
        select(ToolRequestLedger).where(
            ToolRequestLedger.case_id == case_id,
            ToolRequestLedger.request_id == request_id,
        )
    ).first()
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "UNKNOWN_REQUEST_ID", "message": "No dispatched request with this id for this case."},
        )
    if entry.status in ("applied", "failed", "expired"):
        raise HTTPException(
            status_code=409,
            detail={"code": "ALREADY_ACKED", "message": f"Request {request_id} was already acknowledged."},
        )
    if outcome == "applied" and entry.expires_at is not None and datetime.now(timezone.utc) > entry.expires_at:
        # The model was already told the action failed — a late 'applied'
        # ACK must never become a recorded success.
        entry.status = "expired"
        entry.outcome_json = json.dumps(
            {"actual": actual or {}, "error_message": "ACK received after the confirmation window"},
            default=str,
        )
        entry.updated_at = datetime.now(timezone.utc)
        session.add(entry)
        session.commit()
        session.refresh(entry)
        raise HTTPException(
            status_code=409,
            detail={"code": "EXPIRED_REQUEST", "message": f"Request {request_id} expired before acknowledgement."},
        )
    entry.status = "applied" if outcome == "applied" else "failed"
    entry.outcome_json = json.dumps({"actual": actual or {}, "error_message": error_message}, default=str)
    entry.updated_at = datetime.now(timezone.utc)
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return entry
