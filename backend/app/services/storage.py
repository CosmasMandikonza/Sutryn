from __future__ import annotations

"""Media storage service.

Milestone 1: local disk storage with bounded chunked writes.
Interface defined so an S3 adapter can be swapped in by changing
MEDIA_STORAGE_BACKEND without touching the rest of the application.

Security note: media URLs (/media/…) have NO user authentication.
This is explicitly a simulation-only development environment.
Real patient data must NEVER be served without access controls.
"""

import os
from pathlib import Path
from uuid import UUID, uuid4

import aiofiles

from app.config import get_settings

# Chunk size for disk writes (8 MB)
_WRITE_CHUNK = 8 * 1024 * 1024


def _media_root() -> Path:
    settings = get_settings()
    root = Path(settings.media_local_dir)
    root.mkdir(parents=True, exist_ok=True)
    return root


def _case_dir(case_id: UUID) -> Path:
    d = _media_root() / str(case_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def build_stored_filename(original_filename: str) -> str:
    """Generate a UUID-based stored filename preserving the extension."""
    suffix = Path(original_filename).suffix.lower()
    # Only allow safe extensions
    allowed = {".mp4", ".webm", ".mov", ".avi"}
    if suffix not in allowed:
        suffix = ".bin"
    return f"{uuid4()}{suffix}"


async def save_upload_chunked(
    case_id: UUID,
    stored_filename: str,
    file_obj,  # starlette SpooledTemporaryFile / UploadFile.file
    max_bytes: int,
) -> tuple[str, int]:
    """
    Stream *file_obj* to <media_local_dir>/<case_id>/<stored_filename>
    in _WRITE_CHUNK-sized reads.

    Raises ValueError if the total written exceeds max_bytes.
    Cleans up the partial file on overflow before raising.

    Returns (relative_path, size_bytes).
    """
    dest_dir = _case_dir(case_id)
    dest_path = dest_dir / stored_filename
    total = 0

    try:
        async with aiofiles.open(dest_path, "wb") as f:
            while True:
                chunk = await file_obj.read(_WRITE_CHUNK)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    # Clean up before raising
                    await f.flush()
                    break
                await f.write(chunk)
    except Exception:
        # Ensure partial file is removed on any error
        try:
            dest_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise

    if total > max_bytes:
        try:
            dest_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise ValueError(f"Upload exceeds maximum size of {max_bytes} bytes")

    if total == 0:
        try:
            dest_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise ValueError("Uploaded file is empty")

    relative = f"{case_id}/{stored_filename}"
    return relative, dest_path.stat().st_size


def delete_asset(relative_path: str) -> None:
    """Remove a stored asset. Silently ignores missing files."""
    path = get_absolute_path(relative_path)
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def get_absolute_path(relative_path: str) -> Path:
    # Split on forward slashes to build a cross-platform Path
    parts = [p for p in relative_path.replace("\\", "/").split("/") if p]
    if not parts:
        return _media_root()
    return _media_root().joinpath(*parts)


def file_exists(relative_path: str) -> bool:
    """Check whether a stored asset file actually exists on disk."""
    path = get_absolute_path(relative_path)
    return path.is_file()
