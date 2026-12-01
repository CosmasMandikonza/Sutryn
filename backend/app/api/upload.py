from __future__ import annotations

"""
Upload endpoint for surgical video assets.

Accepts multipart/form-data with a single `file` field.
Validates MIME type and size against settings before persisting.
Returns immediately with status=queued; a background worker
(future Milestone 2) will transition to processing→ready|failed.
"""

from datetime import datetime, timezone
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlmodel import Session, select

from app.config import get_settings
from app.db import get_session
from app.models import VideoAsset
from app.schemas import UploadResponse, VideoAssetRead
from app.services.storage import build_stored_filename, save_upload


def _asset_to_read(asset: VideoAsset) -> VideoAssetRead:
    """Build a VideoAssetRead (with computed stream_url) from a DB VideoAsset."""
    return VideoAssetRead(
        id=asset.id,
        case_id=asset.case_id,
        original_filename=asset.original_filename,
        mime_type=asset.mime_type,
        size_bytes=asset.size_bytes,
        duration_seconds=asset.duration_seconds,
        status=asset.status,
        error_message=asset.error_message,
        stream_url=f"/media/{asset.relative_path}",
        created_at=asset.created_at,
        updated_at=asset.updated_at,
    )

router = APIRouter(prefix="/cases/{case_id}/assets", tags=["assets"])


# ---------------------------------------------------------------------------
# Lightweight MIME sniff — read magic bytes without python-magic dependency
# ---------------------------------------------------------------------------

_MAGIC: list[tuple[bytes, int, str]] = [
    (b"\x00\x00\x00\x08ftyp", 0, "video/mp4"),   # MP4 / ISO BMFF with 8-byte size
    (b"\x00\x00\x00\x14ftyp", 0, "video/mp4"),   # MP4 / ISO BMFF with 20-byte size
    (b"\x00\x00\x00\x18ftyp", 0, "video/mp4"),
    (b"\x00\x00\x00\x1cftyp", 0, "video/mp4"),
    (b"\x00\x00\x00\x20ftyp", 0, "video/mp4"),
    (b"\x00\x00\x00\x24ftyp", 0, "video/mp4"),
    (b"ftyp", 4, "video/mp4"),                    # ftyp box at byte 4
    (b"\x1aE\xdf\xa3", 0, "video/webm"),          # WebM/MKV EBML
    (b"\x00\x00\x00\x14ftyp qt  ", 0, "video/quicktime"),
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
    session: Session = Depends(get_session),
):
    from app.models import Case  # local import avoids circular

    # 1. Case must exist
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})

    settings = get_settings()

    # 2. Size guard: read in one shot (stream chunking is Milestone 2 scope)
    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail={"code": "FILE_TOO_LARGE", "message": f"Maximum upload size is {settings.max_upload_bytes} bytes"},
        )

    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "EMPTY_FILE", "message": "Uploaded file is empty"},
        )

    # 3. MIME type validation — sniff magic bytes first, fall back to declared type
    header = data[:64]
    sniffed = _sniff_mime(header)
    declared = (file.content_type or "").split(";")[0].strip()
    mime_type = sniffed or declared

    if mime_type not in settings.allowed_mime_types_set:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail={
                "code": "UNSUPPORTED_MEDIA_TYPE",
                "message": f"File type '{mime_type}' is not supported. Accepted: {', '.join(sorted(settings.allowed_mime_types_set))}",
            },
        )

    # 4. Persist to disk
    original_filename = file.filename or "upload.bin"
    stored_filename = build_stored_filename(original_filename)
    relative_path, size_bytes = await save_upload(case_id, stored_filename, data)

    # 5. Persist metadata
    asset = VideoAsset(
        case_id=case_id,
        original_filename=original_filename,
        stored_filename=stored_filename,
        relative_path=relative_path,
        mime_type=mime_type,
        size_bytes=size_bytes,
        status="queued",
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
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})

    assets = session.exec(
        select(VideoAsset).where(VideoAsset.case_id == case_id).order_by(VideoAsset.created_at.desc())
    ).all()
    return [_asset_to_read(a) for a in assets]


@router.get("/{asset_id}", response_model=VideoAssetRead)
def get_asset(case_id: UUID, asset_id: UUID, session: Session = Depends(get_session)):
    asset = session.get(VideoAsset, asset_id)
    if not asset or asset.case_id != case_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Asset {asset_id} not found in case {case_id}"},
        )
    return _asset_to_read(asset)


@router.delete("/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_asset_endpoint(case_id: UUID, asset_id: UUID, session: Session = Depends(get_session)):
    from app.services.storage import delete_asset

    asset = session.get(VideoAsset, asset_id)
    if not asset or asset.case_id != case_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Asset {asset_id} not found in case {case_id}"},
        )
    delete_asset(asset.relative_path)
    session.delete(asset)
    session.commit()
