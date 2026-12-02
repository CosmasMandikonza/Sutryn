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
    description: Optional[str] = Field(default=None)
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

    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
