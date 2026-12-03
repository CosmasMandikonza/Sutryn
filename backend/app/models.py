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

    # Explicit recording provenance & licensing metadata (never inferred from filename)
    source_attribution: Optional[str] = Field(default=None)
    source_license: Optional[str] = Field(default=None)
    source_url: Optional[str] = Field(default=None)
    source_notes: Optional[str] = Field(default=None)
    # verified | pending_review | synthetic_internal | unknown
    license_review_status: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class ProcessingJob(SQLModel, table=True):
    """
    A durable multimodal preprocessing & inference job scoped to one case and one source asset.

    Tracks deterministic FFmpeg extraction separately from AI provider inference so
    preprocessing success is never misrepresented as AI surgical understanding.
    """

    id: UUID = Field(default_factory=uuid4, primary_key=True)
    case_id: UUID = Field(foreign_key="case.id", index=True)
    asset_id: UUID = Field(foreign_key="videoasset.id", index=True)

    # Job lifecycle: queued | running | completed | partial | failed | unsupported
    status: str = Field(default="queued")
    current_step: str = Field(default="queued")
    # 0–100 derived from actual processing stages, never fabricated
    progress_percent: int = Field(default=0)

    # Cost-bounded deterministic sampling policy
    sampling_fps: float = Field(default=0.5)
    max_frames: int = Field(default=60)
    frames_extracted: int = Field(default=0)

    # Audio detection & extraction (never fabricates transcripts)
    has_audio: Optional[bool] = Field(default=None)
    audio_extracted: bool = Field(default=False)
    audio_relative_path: Optional[str] = Field(default=None)
    audio_duration_seconds: Optional[float] = Field(default=None)
    # no_audio | audio_extracted_no_stt_provider | transcribed | failed | not_available
    transcript_status: str = Field(default="not_available")

    # External AI provider inference state (truthfully separate from FFmpeg preprocessing)
    ai_provider: Optional[str] = Field(default="gemini")
    # not_configured | unavailable | completed | failed | skipped
    ai_inference_status: str = Field(default="not_configured")
    ai_inference_message: Optional[str] = Field(default=None)

    error_message: Optional[str] = Field(default=None)
    attempt_count: int = Field(default=1)

    created_at: datetime = Field(default_factory=_now)
    started_at: Optional[datetime] = Field(default=None)
    completed_at: Optional[datetime] = Field(default=None)
    updated_at: datetime = Field(default_factory=_now)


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
    # Strictly factual description (never fabricated clinical findings)
    summary: str
    metadata_json: Optional[str] = Field(default=None)

    created_at: datetime = Field(default_factory=_now)
