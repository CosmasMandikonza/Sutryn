from __future__ import annotations

"""Media storage service.

Milestone 1: local disk storage.
Interface defined so an S3 adapter can be swapped in by changing
MEDIA_STORAGE_BACKEND without touching the rest of the application.
"""

import os
import shutil
from pathlib import Path
from uuid import UUID, uuid4

import aiofiles

from app.config import get_settings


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


async def save_upload(case_id: UUID, stored_filename: str, file_data: bytes) -> tuple[str, int]:
    """
    Persist *file_data* to <media_local_dir>/<case_id>/<stored_filename>.

    Returns (relative_path, size_bytes).
    """
    dest_dir = _case_dir(case_id)
    dest_path = dest_dir / stored_filename
    async with aiofiles.open(dest_path, "wb") as f:
        await f.write(file_data)
    size = dest_path.stat().st_size
    # Always use forward slashes in the relative path (URL-safe, cross-platform)
    relative = f"{case_id}/{stored_filename}"
    return relative, size


def delete_asset(relative_path: str) -> None:
    """Remove a stored asset. Silently ignores missing files."""
    path = _media_root() / relative_path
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
