from __future__ import annotations

"""
Upload endpoint for surgical video assets.

Accepts multipart/form-data with a single `file` field.

Upload pipeline:
  1. Verify case exists
  2. Stream file to disk with size cap (no full read into memory)
  3. Validate container + video stream with ffprobe
  4. Persist metadata with correct status:
       - "ready"  → file saved + ffprobe confirmed decodable video
       - "failed" → saved but ffprobe rejected it (kept for diagnostics)
  5. Return asset with computed stream_url and accurate duration

NOTE — SIMULATION-ONLY SECURITY BOUNDARY:
  Media URLs (/media/…) have NO user authentication or authorization.
  This server is for local simulation development only.
  Real patient data must NEVER be uploaded or served without access controls.
"""

from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from sqlmodel import Session, select

from app.config import get_settings
from app.db import get_session
from app.models import ProcessingJob, VideoAsset
from app.schemas import UploadResponse, VideoAssetProvenanceUpdate, VideoAssetRead
from app.services.media_validator import MediaValidationError, validate_media_file
from app.services.storage import (
    build_stored_filename,
    delete_asset,
    file_exists,
    get_absolute_path,
    save_upload_chunked,
)


_MEDIA_STATUS_MAP = {
    "queued": "queued",
    "processing": "validating",
    "ready": "validated",
    "failed": "failed",
}


def _derive_analysis_status(asset: VideoAsset, session: Session | None = None) -> str:
    """Derive truthful analysis_status from the latest ProcessingJob (never pretends FFmpeg is AI)."""
    if session is None:
        return "not_indexed"
    latest_job = session.exec(
        select(ProcessingJob)
        .where(ProcessingJob.case_id == asset.case_id, ProcessingJob.asset_id == asset.id)
        .order_by(ProcessingJob.created_at.desc())
    ).first()
    if latest_job is None:
        return "not_indexed"
    if latest_job.status in ("queued", "running"):
        return "processing"
    if latest_job.status == "unsupported":
        return "unsupported"
    if latest_job.status == "failed":
        return "failed"
    if latest_job.status == "completed":
        if latest_job.ai_inference_status == "completed":
            return "indexed"
        return "preprocessed_no_ai"
    return "not_indexed"


def _asset_to_read(asset: VideoAsset, session: Session | None = None) -> VideoAssetRead:
    """Build a VideoAssetRead (with computed stream_url and explicit media/analysis status)."""
    return VideoAssetRead(
        id=asset.id,
        case_id=asset.case_id,
        original_filename=asset.original_filename,
        mime_type=asset.mime_type,
        size_bytes=asset.size_bytes,
        duration_seconds=asset.duration_seconds,
        status=asset.status,
        media_status=_MEDIA_STATUS_MAP.get(asset.status, asset.status),
        analysis_status=_derive_analysis_status(asset, session),
        error_message=asset.error_message,
        source_attribution=asset.source_attribution,
        source_license=asset.source_license,
        source_url=asset.source_url,
        source_notes=asset.source_notes,
        license_review_status=asset.license_review_status,
        source_sha256=asset.source_sha256,
        stream_url=f"/media/{asset.relative_path}",
        created_at=asset.created_at,
        updated_at=asset.updated_at,
    )


router = APIRouter(prefix="/cases/{case_id}/assets", tags=["assets"])


# ---------------------------------------------------------------------------
# Magic-byte MIME sniff — independent of client-declared Content-Type
# ---------------------------------------------------------------------------

_MAGIC: list[tuple[bytes, int, str]] = [
    (b"ftyp", 4, "video/mp4"),                    # ftyp box at byte 4 (most MP4s)
    (b"\x00\x00\x00\x08ftyp", 0, "video/mp4"),
    (b"\x00\x00\x00\x14ftyp", 0, "video/mp4"),
    (b"\x00\x00\x00\x18ftyp", 0, "video/mp4"),
    (b"\x00\x00\x00\x1cftyp", 0, "video/mp4"),
    (b"\x00\x00\x00\x20ftyp", 0, "video/mp4"),
    (b"\x00\x00\x00\x24ftyp", 0, "video/mp4"),
    (b"\x1aE\xdf\xa3", 0, "video/webm"),          # WebM/MKV EBML
    (b"RIFF", 0, "video/x-msvideo"),              # AVI
]


def _sniff_mime(header: bytes) -> str | None:
    for magic, offset, mime in _MAGIC:
        if header[offset : offset + len(magic)] == magic:
            return mime
    return None


def _now() -> datetime:
    return datetime.now(timezone.utc)


@router.post("", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_asset(
    case_id: UUID,
    request: Request,
    file: UploadFile = File(...),
    source_attribution: Optional[str] = Form(default=None),
    source_license: Optional[str] = Form(default=None),
    source_url: Optional[str] = Form(default=None),
    source_notes: Optional[str] = Form(default=None),
    license_review_status: Optional[str] = Form(default=None),
    session: Session = Depends(get_session),
):
    from app.models import Case  # local import avoids circular

    # 1. Case must exist
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"},
        )

    settings = get_settings()
    original_filename = file.filename or "upload.bin"
    stored_filename = build_stored_filename(original_filename)

    # 2. Stream to disk with bounded size (chunked — never loads full file into memory)
    relative_path: str
    size_bytes: int
    try:
        relative_path, size_bytes = await save_upload_chunked(
            case_id,
            stored_filename,
            file,
            settings.max_upload_bytes,
        )
    except ValueError as e:
        msg = str(e)
        if "empty" in msg.lower():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"code": "EMPTY_FILE", "message": "Uploaded file is empty"},
            )
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={
                "code": "FILE_TOO_LARGE",
                "message": f"Upload exceeds maximum size of {settings.max_upload_bytes} bytes",
            },
        )

    # 3. Sniff MIME from the first bytes of the saved file
    abs_path = get_absolute_path(relative_path)
    with open(abs_path, "rb") as fh:
        header = fh.read(64)

    sniffed = _sniff_mime(header)
    declared = (file.content_type or "").split(";")[0].strip()
    mime_type = sniffed or declared

    if mime_type not in settings.allowed_mime_types_set:
        # Clean up the saved file — it's not a supported type
        delete_asset(relative_path)
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail={
                "code": "UNSUPPORTED_MEDIA_TYPE",
                "message": (
                    f"File type '{mime_type}' is not supported. "
                    f"Accepted: {', '.join(sorted(settings.allowed_mime_types_set))}"
                ),
            },
        )

    # 4. FFprobe validation — verify the file is actually decodable
    asset_status = "ready"
    error_message: str | None = None
    duration_seconds: float | None = None

    try:
        media_info = validate_media_file(abs_path)
        duration_seconds = media_info.duration_seconds
        asset_status = "ready"
    except MediaValidationError as e:
        # File saved but not decodable — mark failed, keep for diagnostics
        asset_status = "failed"
        error_message = str(e)

    # 5. Persist metadata (including explicit source provenance if supplied)
    from app.services.temporal import compute_source_sha256

    source_sha256 = compute_source_sha256(abs_path)
    asset = VideoAsset(
        case_id=case_id,
        original_filename=original_filename,
        stored_filename=stored_filename,
        relative_path=relative_path,
        mime_type=mime_type,
        size_bytes=size_bytes,
        duration_seconds=duration_seconds,
        status=asset_status,
        error_message=error_message,
        source_sha256=source_sha256,
        source_attribution=source_attribution.strip() if source_attribution else None,
        source_license=source_license.strip() if source_license else None,
        source_url=source_url.strip() if source_url else None,
        source_notes=source_notes.strip() if source_notes else None,
        license_review_status=license_review_status.strip() if license_review_status else None,
    )
    session.add(asset)
    session.commit()
    session.refresh(asset)

    asset_read = _asset_to_read(asset)
    return UploadResponse(asset=asset_read, stream_url=asset_read.stream_url)


@router.get("", response_model=List[VideoAssetRead])
def list_assets(case_id: UUID, session: Session = Depends(get_session)):
    from app.models import Case  # local import avoids circular

    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"},
        )

    assets = session.exec(
        select(VideoAsset).where(VideoAsset.case_id == case_id).order_by(VideoAsset.created_at.desc())
    ).all()
    return [_asset_to_read(a, session) for a in assets]


@router.get("/{asset_id}", response_model=VideoAssetRead)
def get_asset(case_id: UUID, asset_id: UUID, session: Session = Depends(get_session)):
    asset = session.get(VideoAsset, asset_id)
    if not asset or asset.case_id != case_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Asset {asset_id} not found in case {case_id}"},
        )
    return _asset_to_read(asset, session)


@router.patch("/{asset_id}/provenance", response_model=VideoAssetRead)
def update_asset_provenance(
    case_id: UUID,
    asset_id: UUID,
    payload: VideoAssetProvenanceUpdate,
    session: Session = Depends(get_session),
):
    """Record or update explicit source attribution and licensing metadata on a recording."""
    asset = session.get(VideoAsset, asset_id)
    if not asset or asset.case_id != case_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Asset {asset_id} not found in case {case_id}"},
        )
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(asset, k, v.strip() if isinstance(v, str) else v)
    asset.updated_at = _now()
    session.add(asset)
    session.commit()
    session.refresh(asset)
    return _asset_to_read(asset, session)


@router.delete("/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_asset_endpoint(case_id: UUID, asset_id: UUID, session: Session = Depends(get_session)):
    asset = session.get(VideoAsset, asset_id)
    if not asset or asset.case_id != case_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Asset {asset_id} not found in case {case_id}"},
        )
    delete_asset(asset.relative_path)
    session.delete(asset)
    session.commit()
