from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID, uuid4

from sqlmodel import Field, SQLModel


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Case(SQLModel, table=True):
    """A single surgical case. Identified by a stable UUID."""

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    title: str = Field(index=True)
    procedure_type: Optional[str] = Field(default=None)
    # Free-text description entered by the user. NEVER overwritten by the
    # briefing editor (PR #30 review: briefing PUT must not discard prose).
    description: Optional[str] = Field(default=None)
    # Structured simulation briefing (JSON: simulation_objectives,
    # equipment_notes). Stored SEPARATELY from the user's prose description.
    briefing_json: Optional[str] = Field(default=None)
    # Library classification: "standard" (default) | "example" |
    # "development_fixture". Null reads as standard. Classification is set
    # only through documented migrations/scripts with provenance — never
    # inferred from titles.
    case_class: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class VideoAsset(SQLModel, table=True):
    """A video recording associated with a case."""

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)

    # Original filename as supplied by the user (never trusted for path construction)
    original_filename: str
    # Stored filename on disk — a UUID-based name independent of original
    stored_filename: str
    # Relative path from media_local_dir root
    relative_path: str

    mime_type: str
    size_bytes: int
    duration_seconds: Optional[float] = Field(default=None)

    # Processing lifecycle
    # queued → processing → ready | failed
    status: str = Field(default="queued")
    error_message: Optional[str] = Field(default=None)

    # Explicit recording provenance & licensing metadata (never inferred from filename)
    source_attribution: Optional[str] = Field(default=None)
    source_license: Optional[str] = Field(default=None)
    source_url: Optional[str] = Field(default=None)
    source_notes: Optional[str] = Field(default=None)
    # verified | pending_review | synthetic_internal | unknown
    license_review_status: Optional[str] = Field(default=None)
    # Streamed SHA-256 of the stored source recording (computed at upload; lazily backfilled)
    source_sha256: Optional[str] = Field(default=None, index=True)

    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class ProcessingJob(SQLModel, table=True):
    """
    A durable multimodal preprocessing & inference job scoped to one case and one source asset.

    Two modes (contract §3):
      - "frames": legacy deterministic FFmpeg frame pipeline (offline/infrastructure mode).
      - "temporal": bounded temporal window pipeline with validated structured
        observations, coverage accounting, and partial/failed honesty.
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)

    # Job lifecycle: queued | running | completed | partial | failed | unsupported
    status: str = Field(default="queued")
    current_step: str = Field(default="queued")
    # 0–100 derived from actual processing stages, never fabricated
    progress_percent: int = Field(default=0)

    # Pipeline mode: frames (legacy) | temporal (Issue #8)
    mode: str = Field(default="frames", index=True)

    # Cost-bounded deterministic sampling policy (frames mode)
    sampling_fps: float = Field(default=0.5)
    max_frames: int = Field(default=60)
    frames_extracted: int = Field(default=0)

    # Temporal window policy (temporal mode; contract §3 engineering defaults)
    window_ms: int = Field(default=8000)
    overlap_ms: int = Field(default=2000)
    window_sample_fps: float = Field(default=2.0)
    profile_id: str = Field(default="generic_simulation")
    profile_version: str = Field(default="1.0.0")
    windows_total: int = Field(default=0)
    windows_completed: int = Field(default=0)
    windows_empty: int = Field(default=0)
    windows_failed: int = Field(default=0)
    coverage_status: str = Field(default="pending")  # pending | complete | partial
    source_sha256: Optional[str] = Field(default=None)
    prompt_version: Optional[str] = Field(default=None)
    processing_version: Optional[str] = Field(default=None)
    coverage_note: Optional[str] = Field(default=None)

    # Audio detection & extraction (never fabricates transcripts)
    has_audio: Optional[bool] = Field(default=None)
    audio_extracted: bool = Field(default=False)
    audio_relative_path: Optional[str] = Field(default=None)
    audio_duration_seconds: Optional[float] = Field(default=None)
    # no_audio | audio_extracted_no_stt_provider | transcribed | failed | not_available
    transcript_status: str = Field(default="not_available")

    # External AI provider inference state (truthfully separate from FFmpeg preprocessing)
    ai_provider: Optional[str] = Field(default="gemini")
    # not_configured | unavailable | completed | partial | failed | skipped
    ai_inference_status: str = Field(default="not_configured")
    ai_inference_message: Optional[str] = Field(default=None)

    error_message: Optional[str] = Field(default=None)
    attempt_count: int = Field(default=1)

    created_at: datetime = Field(default_factory=_now)
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)
    updated_at: datetime = Field(default_factory=_now)


class TemporalWindowRecord(SQLModel, table=True):
    """Persisted per-window processing record (status, coverage, provenance)."""

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)
    job_id: UUID = Field(foreign_key="processingjob.id", index=True)

    ordinal: int
    start_ms: int
    end_ms: int
    # pending | running | completed | failed
    status: str = Field(default="pending", index=True)
    clip_relative_path: Optional[str] = Field(default=None)
    provider: Optional[str] = Field(default=None)
    model: Optional[str] = Field(default=None)
    prompt_version: Optional[str] = Field(default=None)
    processing_version: Optional[str] = Field(default=None)
    validation_notes: Optional[str] = Field(default=None)
    error_message: Optional[str] = Field(default=None)
    observation_count: int = Field(default=0)
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class TemporalObservation(SQLModel, table=True):
    """
    A validated, source-time-anchored observation derived from ONE temporal window.

    Absolute start/end were computed SERVER-SIDE and validated against
    0 <= start < end <= asset duration. Invalid provider rows are never persisted.
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)
    job_id: UUID = Field(foreign_key="processingjob.id", index=True)
    window_id: UUID = Field(foreign_key="temporalwindowrecord.id", index=True)

    ordinal: int = 0
    start_ms: int = Field(index=True)
    end_ms: int
    description: str
    visible_instruments_json: Optional[str] = Field(default=None)
    visible_actions_json: Optional[str] = Field(default=None)
    # visible | partial | obscured | unknown
    visibility: str = Field(default="unknown")
    uncertainty_note: Optional[str] = Field(default=None)
    # coarse profile activity or None
    activity_candidate: Optional[str] = Field(default=None, index=True)

    provider: str
    model: Optional[str] = Field(default=None)
    # live_model | deterministic | human | qa_fixture — decided at production
    # time by app.evidence.classify_provider; never inferred downstream.
    evidence_kind: Optional[str] = Field(default=None, index=True)
    source_sha256: Optional[str] = Field(default=None)
    prompt_version: str
    processing_version: str
    created_at: datetime = Field(default_factory=_now)


class ContextStateSnapshot(SQLModel, table=True):
    """
    Deterministic reducer output: a coarse activity state interval derived from
    validated temporal observations (with supporting evidence IDs and reason).
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)
    job_id: UUID = Field(foreign_key="processingjob.id", index=True)

    # coarse activity | uncertain | unknown
    activity: str = Field(index=True)
    start_ms: int = Field(index=True)
    end_ms: int
    supporting_observation_ids: str  # JSON list of TemporalObservation ids
    supporting_count: int
    reason: str
    profile_id: str
    profile_version: str
    reducer_version: str
    created_at: datetime = Field(default_factory=_now)


class ContextCorrection(SQLModel, table=True):
    """
    Append-only reviewer correction event. Rows are NEVER updated or deleted;
    staleness is enforced via expected_revision (monotonic per asset).
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)
    revision: int = Field(index=True)  # 1-based monotonic per asset
    start_ms: int
    end_ms: int
    corrected_activity: str
    reason: str
    actor: str = "local_reviewer"
    source_sha256: Optional[str] = Field(default=None)
    profile_id: Optional[str] = Field(default=None)
    profile_version: Optional[str] = Field(default=None)
    created_at: datetime = Field(default_factory=_now)


class MediaObservation(SQLModel, table=True):
    """
    A time-aligned record derived from a real source recording.

    Every row preserves case_id, asset_id, job_id, original source_media_time_ms,
    and distinct wall-clock received_at so downstream indexing and UI citations can
    seek the exact original footage without altering source clocks.
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)
    job_id: UUID = Field(foreign_key="processingjob.id", index=True)

    # video_frame | audio_track | ai_observation | transcript_segment
    modality: str = Field(index=True)

    # Original source media clock in milliseconds (preserved across sampling changes)
    source_media_time_ms: int = Field(index=True)
    end_media_time_ms: int
    # Distinct wall-clock receipt time when this artifact/observation was produced
    received_at: datetime = Field(default_factory=_now)

    frame_index: Optional[int] = Field(default=None)
    # Relative path under media_local_dir for derived frame JPEG or audio WAV
    artifact_relative_path: Optional[str] = Field(default=None)
    width: Optional[int] = Field(default=None)
    height: Optional[int] = Field(default=None)

    # Provenance: "ffmpeg_preprocessor" for deterministic artifacts, or actual AI model name
    provider: str = Field(default="ffmpeg_preprocessor")
    # Canonical evidence kind (app.evidence) — mirrors carry the producing
    # observation's kind; deterministic artifacts are classified directly.
    evidence_kind: Optional[str] = Field(default=None, index=True)
    # Strictly factual description (never fabricated clinical findings)
    summary: str
    metadata_json: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=_now)
