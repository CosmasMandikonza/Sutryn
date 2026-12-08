from __future__ import annotations

"""
Durable review workflow models (Issue #10/#12, contract §6).

Versioned CheckpointDefinition (educator-defined, non-clinical); per-case
CheckpointInstance with evidence-backed trigger; append-only ReviewDecision
(optimistic concurrency); SourceCapture (server-generated FFmpeg frame with
source hash + actor note). No patient records, no autonomous treatment advice.
"""

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(timezone.utc)


class CheckpointDefinition(SQLModel, table=True):
    """Educator-defined, versioned checkpoint trigger (non-clinical)."""

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    profile_id: str = Field(index=True)
    profile_version: str
    version: int = 1
    trigger_activity: str = Field(index=True)  # coarse profile activity
    review_question: str  # e.g. "Review this object transfer" — never clinical
    required_evidence_count: int = 1
    created_at: datetime = Field(default_factory=_now)


class CheckpointInstance(SQLModel, table=True):
    """A per-case checkpoint candidate generated from validated observations."""

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)
    definition_id: UUID = Field(foreign_key="checkpointdefinition.id")
    # pending_review | confirmed | dismissed | unresolved
    status: str = Field(default="pending_review", index=True)
    state_revision: int = 0
    evidence_ids: str  # JSON list of TemporalObservation ids
    start_ms: int
    end_ms: int
    source_sha256: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class ReviewDecision(SQLModel, table=True):
    """Append-only reviewer decision (optimistic concurrency via expected_revision)."""

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    checkpoint_id: UUID = Field(foreign_key="checkpointinstance.id", index=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    revision: int = Field(index=True)
    # confirmed | dismissed | unresolved
    decision: str
    note: Optional[str] = None
    actor: str = "local_reviewer"
    created_at: datetime = Field(default_factory=_now)


class SourceCapture(SQLModel, table=True):
    """Durable source-frame capture with verified storage."""

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)
    source_sha256: Optional[str] = None
    at_ms: int
    image_relative_path: str
    image_sha256: Optional[str] = None
    actor: str = "local_reviewer"
    note: Optional[str] = None
    created_at: datetime = Field(default_factory=_now)

class ToolRequestLedger(SQLModel, table=True):
    """
    Durable, case-bound record of every session tool request (Issue #8 §5).

    Replaces the in-memory replay set: replayed request_ids are rejected
    across server restarts. The request's case/asset/timestamp are FROZEN at
    dispatch time — consequential effects (capture) must use the frozen
    identity, and the browser ACK records the ACTUAL observed outcome here
    before any voice/typed caller may treat the action as completed.
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: Optional[UUID] = Field(default=None, index=True)
    request_id: str = Field(index=True)
    session_id: str = "typed"
    tool_name: str
    frozen_params_json: str = "{}"
    # dispatched | applied | failed | expired
    status: str = Field(default="dispatched", index=True)
    # ACTUAL observed outcome reported by the frontend after applying the
    # client action (e.g. actual playhead, actual playback state, capture id)
    outcome_json: Optional[str] = Field(default=None)
    # Confirmation window: an 'applied' ACK after this instant is EXPIRED —
    # the model has already been told the action failed, so no side effect
    # may be recorded as success (PR #30 review at 0f913bf).
    expires_at: Optional[datetime] = Field(default=None)
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)

class SessionReportRevision(SQLModel, table=True):
    """
    Immutable saved snapshot of a session report draft (PR #30 review P1).

    Each save freezes the FULL draft payload (findings with provenance,
    captures, decisions, checkpoints, hashes, disclaimer) under a monotonic
    per-case revision_no. Saved revisions are never mutated; later edits or
    new evidence produce NEW revisions.
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    revision_no: int = Field(index=True)
    snapshot_json: str
    actor: str = "local_reviewer"
    created_at: datetime = Field(default_factory=_now)
