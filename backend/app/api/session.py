from __future__ import annotations

"""
Session tool execution API (Issue #11 / contract §5) — typed fallback for voice.

Each endpoint maps to exactly ONE allowlisted tool operation. Case/session are
derived from the route; request_id (idempotency key) from the body. The client
ACK protocol requires the frontend to confirm effect before the model is told
an action succeeded.
"""

from typing import Any, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.db import get_session
from app.models import Case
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


def _require_case(case_id: UUID, session: Session) -> Case:
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    return case


@router.post("/tools/dispatch", response_model=ToolDispatchResponse)
def dispatch_tool(
    case_id: UUID,
    payload: ToolDispatchRequest,
    session: Session = Depends(get_session),
):
    """
    Execute ONE allowlisted tool operation. Each tool maps to exactly one
    endpoint-side operation; tool names are NOT accepted from the model (only
    from the typed frontend or the voice adapter after Gemini function-calling).

    Replayed request_id values are rejected (409). Consequential tools
    (capture_source_frame) return an `ack_required` client_action so the UI
    must confirm before the action is persisted.
    """
    _require_case(case_id, session)
    # Module-level replay ledger persists across requests (not per-call)
    if not hasattr(dispatch_tool, "_seen_request_ids"):
        dispatch_tool._seen_request_ids = set()
    registry = ToolRegistry(
        case_id=case_id,
        session_id=payload.session_id,
        seen_request_ids=dispatch_tool._seen_request_ids,
    )

    req = ToolRequest(
        tool_name=payload.tool_name,
        case_id=case_id,
        asset_id=UUID(payload.asset_id) if payload.asset_id else None,
        session_id=payload.session_id,
        request_id=payload.request_id,
        params=payload.params,
    )
    result: ToolResult = registry.execute(req, session)
    return ToolDispatchResponse(
        tool_name=result.tool_name,
        status=result.status,
        message=result.message,
        data=result.data,
        client_action=result.client_action,
    )


@router.get("/tools", response_model=list[str])
def list_available_tools(case_id: UUID, session: Session = Depends(get_session)):
    """Return the allowlisted tool names for this case's session."""
    _require_case(case_id, session)
    return sorted(ToolRegistry.ALLOWED_TOOLS)
