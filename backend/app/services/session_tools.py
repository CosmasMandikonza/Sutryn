from __future__ import annotations

"""
Shared typed tool registry (Issue #11, contract §5).

Every tool is a typed, validated, allowlisted operation. The registry is used by
BOTH the voice session adapter AND the typed HTTP fallback so voice and typed
controls execute identical server-side logic with identical authorization
(case/session derived from context, never from client-supplied parameters).

Security invariants:
  - Case/asset ownership verified server-side before execution.
  - Tool names NOT accepted from the client request payload (each endpoint maps
    to exactly one tool operation).
  - Replayed request IDs rejected (nonce cache per session).
  - Consequential/persistent actions (capture) require explicit user intent.
"""

from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from fastapi import HTTPException
from sqlmodel import Session, select

from app.models import MediaObservation, ProcessingJob, TemporalObservation, VideoAsset
from app.services.context_pipeline import _state_at, derive_context_states
from app.services.procedure_profiles import get_profile
from app.services.memory_engine import LocalSQLiteFTSMemoryEngine


@dataclass
class ToolRequest:
    """A validated tool invocation from voice or typed UI."""

    tool_name: str
    case_id: UUID
    asset_id: UUID | None
    session_id: str
    request_id: str  # idempotency key; replayed IDs rejected
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """Result of executing a registered tool against real application state."""

    tool_name: str
    status: Literal["ok", "no_evidence_found", "not_found", "unavailable", "failed"]
    message: str
    data: dict[str, Any] = field(default_factory=dict)
    # Set when the tool requires a client-side action (seek/scroll/etc.) —
    # the model is told "acknowledged" only AFTER the frontend confirms effect.
    client_action: dict[str, Any] = field(default_factory=dict)


# Tools that require explicit user intent (never voice-only auto-confirmed)
CONSEQUENTIAL_TOOLS = {"capture_source_frame"}


class ToolRegistry:
    """Typed allowlisted tool dispatch bound to a session + case context."""

    # The ONLY tools this server exposes — no dynamic tool name acceptance.
    ALLOWED_TOOLS = frozenset({
        "search_evidence",
        "open_citation",
        "set_playback",
        "seek_source",
        "open_reference_anatomy",
        "focus_structure",
        "capture_source_frame",
        "get_context",
        "get_session_report",
    })

    def __init__(self, case_id: UUID, session_id: str, seen_request_ids: set[str] | None = None):
        self.case_id = case_id
        self.session_id = session_id
        self._seen_request_ids = seen_request_ids if seen_request_ids is not None else set()

    def check_replay(self, request_id: str) -> None:
        """Reject replayed request IDs; tracks across requests via shared set."""
        if request_id in self._seen_request_ids:
            raise HTTPException(
                status_code=409,
                detail={"code": "REPLAYED_REQUEST_ID", "message": f"request_id {request_id} was already processed."},
            )
        self._seen_request_ids.add(request_id)

    def validate_tool_name(self, tool_name: str) -> None:
        if tool_name not in self.ALLOWED_TOOLS:
            raise HTTPException(
                status_code=400,
                detail={"code": "UNKNOWN_TOOL", "message": f"Tool '{tool_name}' is not in the allowlist."},
            )

    def execute(self, req: ToolRequest, session: Session) -> ToolResult:
        """Dispatch a validated tool request. Never accepts arbitrary tool names."""
        self.validate_tool_name(req.tool_name)
        self.check_replay(req.request_id)

        dispatch = {
            "search_evidence": self._search_evidence,
            "open_citation": self._open_citation,
            "set_playback": self._set_playback,
            "seek_source": self._seek_source,
            "open_reference_anatomy": self._open_reference_anatomy,
            "focus_structure": self._focus_structure,
            "capture_source_frame": self._capture_source_frame,
            "get_context": self._get_context,
            "get_session_report": self._get_session_report,
        }
        handler = dispatch[req.tool_name]
        return handler(req, session)

    # --- Tool implementations -------------------------------------------------

    def _search_evidence(self, req: ToolRequest, session: Session) -> ToolResult:
        query = str(req.params.get("query", "")).strip()
        mode = str(req.params.get("mode", "multimodal"))
        if not query:
            return ToolResult(tool_name=req.tool_name, status="failed", message="Empty query.")
        from app.services.memory_engine import get_memory_engine
        engine = get_memory_engine(session)
        result = engine.search(self.case_id, query, mode=mode, limit=5)
        if result.status != "ok" or not result.hits:
            return ToolResult(
                tool_name=req.tool_name,
                status="no_evidence_found",
                message=result.message,
                data={"query": query, "result_status": result.status},
            )
        top = result.hits[0]
        return ToolResult(
            tool_name=req.tool_name,
            status="ok",
            message=f"Found {len(result.hits)} citation(s); top match at {top.start_ms}ms.",
            data={
                "hits": [
                    {
                        "source_asset_id": str(h.source_asset_id),
                        "start_ms": h.start_ms,
                        "end_ms": h.end_ms,
                        "excerpt": h.excerpt_text[:200],
                        "model_generated": h.model_generated,
                        "evidence_kind": h.evidence_kind,
                        "provider": h.provider,
                        "uncertainty_note": h.uncertainty_note,
                    }
                    for h in result.hits[:5]
                ],
            },
            client_action={
                "action": "show_search_results",
                "citations": [
                    {"asset_id": str(h.source_asset_id), "start_ms": h.start_ms}
                    for h in result.hits[:5]
                ],
            },
        )

    def _open_citation(self, req: ToolRequest, session: Session) -> ToolResult:
        # Review corr. 2: resolve STORED observation/citation ID, not arbitrary timestamp
        observation_id = req.params.get("observation_id")
        if not observation_id:
            return ToolResult(tool_name=req.tool_name, status="failed", message="observation_id required.")
        obs = session.get(TemporalObservation, UUID(str(observation_id)))
        if not obs or obs.case_id != self.case_id:
            return ToolResult(tool_name=req.tool_name, status="not_found", message="Observation not found in this case.")
        asset = session.get(VideoAsset, obs.asset_id)
        if not asset:
            return ToolResult(tool_name=req.tool_name, status="not_found", message="Recording not found.")
        return ToolResult(
            tool_name=req.tool_name,
            status="ok",
            message=f"Opening {asset.original_filename} at {obs.start_ms}ms.",
            data={"description": obs.description, "visibility": obs.visibility},
            client_action={
                "action": "seek_and_select",
                "asset_id": str(obs.asset_id),
                "start_ms": obs.start_ms,
            },
        )

    def _set_playback(self, req: ToolRequest, session: Session) -> ToolResult:
        state = str(req.params.get("state", ""))
        if state not in ("paused", "playing"):
            return ToolResult(tool_name=req.tool_name, status="failed", message="state must be 'paused' or 'playing'.")
        return ToolResult(
            tool_name=req.tool_name,
            status="ok",
            message=f"Setting playback to {state}.",
            client_action={"action": "set_playback", "state": state},
        )

    def _seek_source(self, req: ToolRequest, session: Session) -> ToolResult:
        asset_id = req.params.get("asset_id")
        at_ms = req.params.get("at_ms")
        if not asset_id or at_ms is None:
            return ToolResult(tool_name=req.tool_name, status="failed", message="asset_id and at_ms required.")
        aid = UUID(str(asset_id))
        asset = session.get(VideoAsset, aid)
        if not asset or asset.case_id != self.case_id:
            return ToolResult(tool_name=req.tool_name, status="not_found", message="Asset not found in this case.")
        return ToolResult(
            tool_name=req.tool_name,
            status="ok",
            message=f"Seeking {asset.original_filename} to {at_ms}ms.",
            client_action={"action": "seek", "asset_id": str(aid), "at_ms": int(at_ms)},
        )

    def _open_reference_anatomy(self, req: ToolRequest, session: Session) -> ToolResult:
        return ToolResult(
            tool_name=req.tool_name,
            status="ok",
            message="Opening reference anatomy viewer.",
            client_action={"action": "open_anatomy"},
        )

    def _focus_structure(self, req: ToolRequest, session: Session) -> ToolResult:
        structure_id = str(req.params.get("structure_id", ""))
        if not structure_id:
            return ToolResult(tool_name=req.tool_name, status="failed", message="structure_id required.")
        return ToolResult(
            tool_name=req.tool_name,
            status="ok",
            message=f"Focusing structure {structure_id}.",
            client_action={"action": "focus_structure", "structure_id": structure_id},
        )

    def _capture_source_frame(self, req: ToolRequest, session: Session) -> ToolResult:
        """Consequential action: requires explicit user intent — NEVER applied
        on voice/typed dispatch alone. Model-supplied asset/time hints are
        VALIDATED server-side; the frontend must still apply its own FROZEN
        source identity (active recording + playhead at request time) and
        confirm before anything persists."""
        params = dict(req.params)
        hint_asset = params.get("asset_id")
        if hint_asset:
            try:
                aid = UUID(str(hint_asset))
            except ValueError:
                return ToolResult(tool_name=req.tool_name, status="failed", message="asset_id is not a valid id.")
            asset = session.get(VideoAsset, aid)
            if not asset or asset.case_id != self.case_id:
                return ToolResult(tool_name=req.tool_name, status="not_found", message="Asset not found in this case.")
            params["asset_id"] = str(aid)
        hint_at = params.get("at_ms")
        if hint_at is not None:
            try:
                params["at_ms"] = int(hint_at)
                if params["at_ms"] < 0:
                    return ToolResult(tool_name=req.tool_name, status="failed", message="at_ms must be >= 0.")
            except (TypeError, ValueError):
                return ToolResult(tool_name=req.tool_name, status="failed", message="at_ms must be an integer.")
        params["require_frontend_frozen_identity"] = True
        return ToolResult(
            tool_name=req.tool_name,
            status="ok",
            message="Capture requested — awaiting explicit frontend confirmation.",
            client_action={"action": "capture_source_frame", "params": params},
        )

    def _get_context(self, req: ToolRequest, session: Session) -> ToolResult:
        asset_id = req.params.get("asset_id")
        at_ms = req.params.get("at_ms")
        if not asset_id or at_ms is None:
            return ToolResult(tool_name=req.tool_name, status="failed", message="asset_id and at_ms required.")
        aid = UUID(str(asset_id))
        asset = session.get(VideoAsset, aid)
        if not asset or asset.case_id != self.case_id:
            return ToolResult(tool_name=req.tool_name, status="not_found", message="Asset not found in this case.")

        latest_temporal = session.exec(
            select(ProcessingJob)
            .where(
                ProcessingJob.case_id == self.case_id,
                ProcessingJob.asset_id == aid,
                ProcessingJob.mode == "temporal",
                ProcessingJob.status.in_(("completed", "partial")),  # type: ignore[attr-defined]
            )
            .order_by(ProcessingJob.created_at.desc())
        ).first()
        if latest_temporal is None:
            return ToolResult(
                tool_name=req.tool_name,
                status="unavailable",
                message="No temporal analysis available for this recording.",
            )

        profile = get_profile(latest_temporal.profile_id)
        obs_rows = session.exec(
            select(TemporalObservation).where(TemporalObservation.job_id == latest_temporal.id)
        ).all()
        observations = [
            {
                "id": str(o.id),
                "start_ms": o.start_ms,
                "end_ms": o.end_ms,
                "activity_candidate": o.activity_candidate,
                "visibility": o.visibility,
            }
            for o in obs_rows
        ]
        states = derive_context_states(
            observations=observations,
            corrections=[],
            profile_id=profile.id,
            profile_version=profile.version,
            min_supporting=profile.min_supporting,
            at_ms=int(at_ms),
            derivation_mode="causal",
            source_sha256=asset.source_sha256,
        )
        state = _state_at(states, int(at_ms))
        if state is None:
            return ToolResult(
                tool_name=req.tool_name,
                status="no_evidence_found",
                message=f"No validated observation covers or precedes {at_ms}ms.",
            )
        return ToolResult(
            tool_name=req.tool_name,
            status="ok",
            message=f"Context at {at_ms}ms: {state['activity']} (confidence: {state['confidence']}).",
            data={
                "activity": state["activity"],
                "confidence": state["confidence"],
                "reason": state["reason"],
            },
        )

    def _get_session_report(self, req: ToolRequest, session: Session) -> ToolResult:
        # Report is a WS-D feature; here we return an honest stub pointing to the report endpoint
        return ToolResult(
            tool_name=req.tool_name,
            status="unavailable",
            message="Session report requires a completed review workflow (Workstream D). Use GET /api/cases/{case_id}/reports when available.",
        )
