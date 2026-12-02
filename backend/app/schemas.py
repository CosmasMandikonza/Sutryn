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
    sampling_fps: float = Field(default=0.5, ge=0.1, le=2.0)
    max_frames: int = Field(default=60, ge=1, le=120)
    force_reprocess: bool = Field(default=False)


class ProcessingJobRead(BaseModel):
    id: UUID
    case_id: UUID
    asset_id: UUID
    status: str
    current_step: str
    progress_percent: int
    sampling_fps: float
    max_frames: int
    frames_extracted: int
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
    deterministic_events_count: int
    videodb_configured: bool
    gemini_configured: bool
    message: str


# ---------------------------------------------------------------------------
# Error schema
# ---------------------------------------------------------------------------


class ErrorDetail(BaseModel):
    code: str
    message: str
    field: Optional[str] = None
