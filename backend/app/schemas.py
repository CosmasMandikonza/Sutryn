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
    # Computed at serialization time — not stored in DB
    stream_url: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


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
# Error schema
# ---------------------------------------------------------------------------


class ErrorDetail(BaseModel):
    code: str
    message: str
    field: Optional[str] = None
