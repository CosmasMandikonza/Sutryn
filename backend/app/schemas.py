from __future__ import annotations

"""
Pydantic request / response schemas for the Cases and Upload APIs.

These are distinct from the SQLModel table models so that the HTTP
contract can evolve independently of the DB schema.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Case schemas
# ---------------------------------------------------------------------------


class CaseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    procedure_type: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = Field(default=None, max_length=1000)


class CaseUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    procedure_type: Optional[str] = Field(default=None, max_length=100)
    description: Optional[str] = Field(default=None, max_length=1000)


class CaseRead(BaseModel):
    id: UUID
    title: str
    procedure_type: Optional[str]
    description: Optional[str]
    # Real server-derived case library summary fields (backwards-compatible defaults)
    asset_count: int = 0
    total_duration_seconds: Optional[float] = None
    poster_url: Optional[str] = None
    media_status: str = "empty"
    analysis_status: str = "not_indexed"
    indexed_event_count: int = 0
    # standard | example | development_fixture (null reads as standard)
    case_class: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# VideoAsset schemas
# ---------------------------------------------------------------------------


class VideoAssetRead(BaseModel):
    id: UUID
    case_id: UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    duration_seconds: Optional[float]
    # Backwards-compatible media status ("queued" | "processing" | "ready" | "failed")
    status: str
    # Explicit separation between media-file validation and future AI indexing (Issues #6/#7)
    media_status: str
    analysis_status: str
    error_message: Optional[str]
    source_attribution: Optional[str] = None
    source_license: Optional[str] = None
    source_url: Optional[str] = None
    source_notes: Optional[str] = None
    license_review_status: Optional[str] = None
    source_sha256: Optional[str] = None
    # Computed at serialization time — not stored in DB
    stream_url: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class VideoAssetProvenanceUpdate(BaseModel):
    source_attribution: Optional[str] = Field(default=None, max_length=200)
    source_license: Optional[str] = Field(default=None, max_length=100)
    source_url: Optional[str] = Field(default=None, max_length=500)
    source_notes: Optional[str] = Field(default=None, max_length=1000)
    license_review_status: Optional[str] = Field(
        default=None,
        pattern="^(verified|pending_review|synthetic_internal|unknown)$",
    )


class UploadResponse(BaseModel):
    asset: VideoAssetRead
    stream_url: str  # URL to stream the uploaded video


# ---------------------------------------------------------------------------
# Multimodal Processing & Observation schemas (Issue #6)
# ---------------------------------------------------------------------------


class ProcessingRequest(BaseModel):
    # Pipeline mode: "frames" (legacy deterministic) | "temporal" (Issue #8)
    mode: str = Field(default="frames", pattern="^(frames|temporal)$")
    sampling_fps: float = Field(default=0.5, ge=0.1, le=2.0)
    max_frames: int = Field(default=60, ge=1, le=120)
    force_reprocess: bool = Field(default=False)
    # Temporal mode parameters (contract §3 engineering defaults, validated server-side)
    profile_id: Optional[str] = Field(default=None, max_length=64)
    window_seconds: int = Field(default=8, ge=4, le=20)
    overlap_seconds: int = Field(default=2, ge=0, le=4)
    window_sample_fps: float = Field(default=2.0, ge=0.5, le=4.0)


class ProcessingJobRead(BaseModel):
    id: UUID
    case_id: UUID
    asset_id: UUID
    status: str
    current_step: str
    progress_percent: int
    mode: str = "frames"
    sampling_fps: float
    max_frames: int
    frames_extracted: int
    # Temporal mode fields (Issue #8)
    window_ms: Optional[int] = None
    overlap_ms: Optional[int] = None
    window_sample_fps: Optional[float] = None
    profile_id: Optional[str] = None
    profile_version: Optional[str] = None
    windows_total: int = 0
    windows_completed: int = 0
    windows_failed: int = 0
    coverage_status: str = "pending"
    coverage_note: Optional[str] = None
    source_sha256: Optional[str] = None
    prompt_version: Optional[str] = None
    processing_version: Optional[str] = None
    has_audio: Optional[bool]
    audio_extracted: bool
    audio_url: Optional[str] = None
    audio_duration_seconds: Optional[float]
    transcript_status: str
    ai_provider: Optional[str]
    ai_inference_status: str
    ai_inference_message: Optional[str]
    error_message: Optional[str]
    attempt_count: int
    created_at: datetime
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    updated_at: datetime

    model_config = {"from_attributes": True}


class MediaObservationRead(BaseModel):
    id: UUID
    case_id: UUID
    asset_id: UUID
    job_id: UUID
    modality: str
    source_media_time_ms: int
    end_media_time_ms: int
    received_at: datetime
    frame_index: Optional[int]
    artifact_url: Optional[str] = None
    width: Optional[int]
    height: Optional[int]
    provider: str
    summary: str
    metadata_json: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Case-Scoped Memory Engine schemas (Issue #7 / SUT-06)
# ---------------------------------------------------------------------------


class MemorySearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=400)
    mode: str = Field(default="multimodal", pattern="^(spoken|visual|multimodal)$")
    limit: int = Field(default=10, ge=1, le=50)
    provider: Optional[str] = Field(default=None, pattern="^(local|videodb)$")


class MemoryIndexRequest(BaseModel):
    asset_id: Optional[UUID] = None
    provider: Optional[str] = Field(default=None, pattern="^(local|videodb)$")


class MemoryCitationRead(BaseModel):
    case_id: UUID
    source_asset_id: UUID
    start_ms: int
    end_ms: int
    excerpt_text: str
    modality: str
    extraction_source: str
    provider: str
    model_metadata: str
    model_generated: bool
    # live_model | deterministic | human | qa_fixture (app.evidence)
    evidence_kind: Optional[str] = None
    uncertainty_note: Optional[str] = None
    artifact_url: Optional[str] = None
    recording_filename: Optional[str] = None
    relevance_score: Optional[float] = None
    relevance_is_not_truth: bool = True


class MemorySearchResponse(BaseModel):
    case_id: UUID
    query: str
    mode: str
    status: str
    provider: str
    hits: list[MemoryCitationRead]
    message: str


class MemoryIndexStatusRead(BaseModel):
    case_id: UUID
    state: str
    provider: str
    enabled_modalities: list[str]
    indexed_asset_ids: list[UUID]
    indexed_document_count: int
    ai_observations_count: int
    qa_fixture_count: int = 0
    unverified_count: int = 0
    deterministic_events_count: int
    videodb_configured: bool
    gemini_configured: bool
    message: str


# ---------------------------------------------------------------------------
# Temporal Context / Timeline / Corrections schemas (Issue #8, contract §3)
# ---------------------------------------------------------------------------


class ContextCorrectionRequest(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(gt=0)
    corrected_activity: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=1, max_length=500)
    actor: str = Field(default="local_reviewer", max_length=64)
    expected_revision: int = Field(ge=0)


class ContextCorrectionRead(BaseModel):
    id: UUID
    case_id: UUID
    asset_id: UUID
    revision: int
    start_ms: int
    end_ms: int
    corrected_activity: str
    reason: str
    actor: str
    created_at: datetime

    model_config = {"from_attributes": True}


class ContextStateRead(BaseModel):
    activity: str
    start_ms: int
    end_ms: int
    supporting_observation_ids: list[UUID]
    supporting_count: int
    reason: str
    confidence: str  # derived | uncertain | reviewer_correction
    profile_id: str
    profile_version: str


class ContextObservationRead(BaseModel):
    id: UUID
    start_ms: int
    end_ms: int
    description: str
    visibility: str
    activity_candidate: Optional[str] = None
    uncertainty_note: Optional[str] = None
    provider: str
    model: Optional[str] = None
    evidence_kind: Optional[str] = None


class ContextWindowRead(BaseModel):
    id: UUID
    ordinal: int
    start_ms: int
    end_ms: int
    status: str
    provider: Optional[str] = None
    model: Optional[str] = None
    validation_notes: Optional[str] = None
    error_message: Optional[str] = None


class ContextAtResponse(BaseModel):
    case_id: UUID
    asset_id: UUID
    at_ms: int
    activity: str  # coarse activity | uncertain | unknown
    interval_start_ms: Optional[int] = None
    interval_end_ms: Optional[int] = None
    supporting_observation_ids: list[UUID] = []
    supporting_count: int = 0
    reason: str
    confidence: str
    profile_id: str
    profile_version: str
    derived_from: str  # "historical_observations_only" | "full_timeline"
    observation: Optional[ContextObservationRead] = None
    # Provenance of the supporting observations backing this state (PR #30 P0)
    evidence_kinds: list[str] = []
    qa_fixture_support: bool = False


class ContextTimelineResponse(BaseModel):
    case_id: UUID
    asset_id: UUID
    profile_id: str
    profile_version: str
    mode: str
    job_id: Optional[UUID] = None
    job_status: Optional[str] = None
    coverage_status: str  # pending | complete | partial
    coverage_note: Optional[str] = None
    coverage_start_ms: int = 0
    coverage_end_ms: int = 0
    windows_total: int = 0
    windows_completed: int = 0
    windows_failed: int = 0
    duration_ms: Optional[int] = None
    states: list[ContextStateRead] = []
    observations: list[ContextObservationRead] = []
    windows: list[ContextWindowRead] = []


# ---------------------------------------------------------------------------
# Error schema
# ---------------------------------------------------------------------------


class ErrorDetail(BaseModel):
    code: str
    message: str
    field: Optional[str] = None
