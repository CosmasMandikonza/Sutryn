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
# Error schema
# ---------------------------------------------------------------------------


class ErrorDetail(BaseModel):
    code: str
    message: str
    field: Optional[str] = None
