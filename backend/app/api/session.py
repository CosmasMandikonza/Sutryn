from __future__ import annotations

"""
Session tool execution API (Issue #11 / contract §5) — typed fallback for voice.

Each endpoint maps to exactly ONE allowlisted tool operation. Case/session are
derived from the route; request_id (idempotency key) from the body.

PR #30 review (binding): requests are recorded in a DURABLE, case-bound
ledger — replayed request_ids are rejected across server restarts, the
request's case/asset/timestamp identity is frozen at dispatch, and the
browser ACK endpoint records the ACTUAL observed outcome. The voice adapter
must relay a tool response to the model ONLY after this ledger shows the
action was applied (or honestly failed) — never on dispatch alone.
"""

import json
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.db import get_session
from app.models import Case
from app.models_review import ToolRequestLedger
from app.services.session_tools import ToolRegistry, ToolRequest, ToolResult

router = APIRouter(prefix="/cases/{case_id}/session", tags=["session"])


class ToolDispatchRequest(BaseModel):
    tool_name: str = Field(min_length=1, max_length=64)
    session_id: str = Field(min_length=1, max_length=128)
    request_id: str = Field(min_length=1, max_length=128)
    asset_id: Optional[str] = Field(default=None, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)


class ToolDispatchResponse(BaseModel):
    tool_name: str
    status: str
    message: str
    data: dict[str, Any]
    client_action: dict[str, Any]
    # Echoed so the browser can ACK the exact request it executed.
    request_id: str = ""
    # When true, the caller MUST POST /session/tools/ack with the actual
    # observed outcome before the action may be reported as completed.
    ack_required: bool = False


class ToolAckRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=128)
    # applied | failed
    outcome: str = Field(pattern="^(applied|failed)$")
    actual: dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = Field(default=None, max_length=500)


def _require_case(case_id: UUID, session: Session) -> Case:
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    return case


def _ledger_entry(
    case_id: UUID,
    session: Session,
    payload: ToolDispatchRequest,
    asset_uuid: Optional[UUID],
) -> ToolRequestLedger:
    """Create the durable ledger row, rejecting replayed request ids."""
    existing = session.exec(
        select(ToolRequestLedger).where(
            ToolRequestLedger.case_id == case_id,
            ToolRequestLedger.request_id == payload.request_id,
        )
    ).first()
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "REPLAYED_REQUEST_ID",
                "message": f"request_id {payload.request_id} was already processed for this case.",
            },
        )
    entry = ToolRequestLedger(
        case_id=case_id,
        asset_id=asset_uuid,
        request_id=payload.request_id,
        session_id=payload.session_id,
        tool_name=payload.tool_name,
        frozen_params_json=json.dumps(payload.params, default=str),
    )
    session.add(entry)
    session.commit()
    session.refresh(entry)
    return entry


@router.post("/tools/dispatch", response_model=ToolDispatchResponse)
def dispatch_tool(
    case_id: UUID,
    payload: ToolDispatchRequest,
    session: Session = Depends(get_session),
):
    """
    Execute ONE allowlisted tool operation. Tool names are NOT accepted from
    the model (only from the typed frontend or the voice adapter after
    Gemini function-calling). Consequential tools return ack_required client
    actions; even non-consequential seeks/playback must be ACKed with the
    actual observed effect before completion may be claimed.
    """
    _require_case(case_id, session)
    asset_uuid = UUID(payload.asset_id) if payload.asset_id else None
    entry = _ledger_entry(case_id, session, payload, asset_uuid)

    # The registry's own in-process replay set stays as a second guard, fed
    # with this request's id so its semantics are unchanged.
    registry = ToolRegistry(
        case_id=case_id,
        session_id=payload.session_id,
        seen_request_ids=set(),
    )
    req = ToolRequest(
        tool_name=payload.tool_name,
        case_id=case_id,
        asset_id=asset_uuid,
        session_id=payload.session_id,
        request_id=payload.request_id,
        params=payload.params,
    )
    result: ToolResult = registry.execute(req, session)

    ack_required = bool(result.client_action)
    entry.status = "dispatched"
    entry.updated_at = datetime.now(timezone.utc)
    session.add(entry)
    session.commit()

    return ToolDispatchResponse(
        tool_name=result.tool_name,
        status=result.status,
        message=result.message,
        data=result.data,
        client_action=result.client_action,
        request_id=payload.request_id,
        ack_required=ack_required,
    )


@router.post("/tools/ack", response_model=dict)
def ack_tool(
    case_id: UUID,
    payload: ToolAckRequest,
    session: Session = Depends(get_session),
):
    """
    Record the ACTUAL observed outcome of a dispatched tool's client action.
    The voice adapter relays the tool response to the model only after the
    matching ledger row shows applied/failed with these actual details.
    """
    _require_case(case_id, session)
    entry = session.exec(
        select(ToolRequestLedger).where(
            ToolRequestLedger.case_id == case_id,
            ToolRequestLedger.request_id == payload.request_id,
        )
    ).first()
    if entry is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "UNKNOWN_REQUEST_ID", "message": "No dispatched request with this id for this case."},
        )
    if entry.status in ("applied", "failed"):
        raise HTTPException(
            status_code=409,
            detail={"code": "ALREADY_ACKED", "message": f"Request {payload.request_id} was already acknowledged."},
        )
    entry.status = "applied" if payload.outcome == "applied" else "failed"
    entry.outcome_json = json.dumps(
        {"actual": payload.actual, "error_message": payload.error_message},
        default=str,
    )
    entry.updated_at = datetime.now(timezone.utc)
    session.add(entry)
    session.commit()
    return {
        "request_id": entry.request_id,
        "tool_name": entry.tool_name,
        "status": entry.status,
    }


@router.get("/tools", response_model=list[str])
def list_available_tools(case_id: UUID, session: Session = Depends(get_session)):
    """Return the allowlisted tool names for this case's session."""
    _require_case(case_id, session)
    return sorted(ToolRegistry.ALLOWED_TOOLS)
