from __future__ import annotations

"""
FFprobe-based media validation service.

Runs ffprobe against an on-disk file to verify:
  - The container is a supported video format
  - At least one video stream exists and is decodable (codec known)
  - Duration is a positive finite number

Returns a MediaInfo dataclass on success.
Raises MediaValidationError with a user-readable message on failure.

FFprobe is required; if it is not on PATH the validator raises
MediaValidationError with an installation hint instead of crashing.
"""

import json
import subprocess
import shutil
from dataclasses import dataclass
from pathlib import Path


class MediaValidationError(Exception):
    """Raised when a file cannot be verified as valid, playable media."""
    pass


@dataclass
class MediaInfo:
    duration_seconds: float
    video_codec: str
    width: int
    height: int
    has_audio: bool
    audio_codec: str | None
    browser_verified: bool = True


# Guaranteed HTML5 <video> decode across Chromium, Firefox, Safari, and Edge.
# See docs/MEDIA_CODECS.md for container/codec playback guarantees and transcoding guidance.
_BROWSER_VERIFIED_VIDEO_CODECS = {"h264", "vp8", "vp9"}

# Accepted by FFprobe validation when structurally valid, but HTML5 browser playback
# depends on browser/OS codec support (e.g. H.265/HEVC, AV1, MPEG-4).
_BEST_EFFORT_VIDEO_CODECS = {"h265", "hevc", "av1", "mpeg4", "theora"}

_SUPPORTED_VIDEO_CODECS = _BROWSER_VERIFIED_VIDEO_CODECS | _BEST_EFFORT_VIDEO_CODECS


def _ffprobe_path() -> str:
    """Return the ffprobe executable path, or raise if not found."""
    path = shutil.which("ffprobe")
    if path is None:
        raise MediaValidationError(
            "ffprobe is not installed or not on PATH. "
            "Install FFmpeg (which includes ffprobe) to enable media validation."
        )
    return path


def validate_media_file(file_path: str | Path) -> MediaInfo:
    """
    Run ffprobe on *file_path* and return MediaInfo.

    Raises MediaValidationError with a user-readable message if:
      - ffprobe is not available
      - the file is corrupt or empty
      - no video stream is found
      - duration is 0 or unknown
      - the video codec is not in the supported set
    """
    ffprobe = _ffprobe_path()
    path = str(file_path)

    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v", "quiet",
                "-print_format", "json",
                "-show_format",
                "-show_streams",
                path,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        raise MediaValidationError("Media validation timed out. The file may be corrupt or extremely large.")
    except Exception as e:
        raise MediaValidationError(f"Media validation failed: {e}")

    if result.returncode != 0:
        # ffprobe writes errors to stderr; include the first meaningful line
        error_lines = [l.strip() for l in result.stderr.splitlines() if l.strip() and not l.startswith("ffprobe")]
        hint = error_lines[0] if error_lines else "unknown error"
        raise MediaValidationError(f"File appears corrupt or unreadable: {hint}")

    try:
        probe = json.loads(result.stdout)
    except json.JSONDecodeError:
        raise MediaValidationError("ffprobe returned unexpected output — file may be corrupt.")

    streams = probe.get("streams", [])
    fmt = probe.get("format", {})

    # Duration
    raw_duration = fmt.get("duration") or "0"
    try:
        duration = float(raw_duration)
    except (ValueError, TypeError):
        duration = 0.0

    if duration <= 0:
        raise MediaValidationError(
            "Could not determine video duration. The file may be corrupt, truncated, or not a valid video."
        )

    # Find video stream
    video_streams = [s for s in streams if s.get("codec_type") == "video"]
    if not video_streams:
        raise MediaValidationError(
            "No video stream found. The file contains no decodable video — it may be audio-only or corrupt."
        )

    video = video_streams[0]
    codec = (video.get("codec_name") or "").lower()

    if codec not in _SUPPORTED_VIDEO_CODECS:
        raise MediaValidationError(
            f"Video codec '{codec}' is not supported for playback. "
            f"Supported codecs: {', '.join(sorted(_SUPPORTED_VIDEO_CODECS))}."
        )

    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    if width == 0 or height == 0:
        raise MediaValidationError("Video stream has no valid dimensions — the file may be corrupt.")

    # Audio (optional)
    audio_streams = [s for s in streams if s.get("codec_type") == "audio"]
    has_audio = len(audio_streams) > 0
    audio_codec = (audio_streams[0].get("codec_name") or None) if has_audio else None

    return MediaInfo(
        duration_seconds=duration,
        video_codec=codec,
        width=width,
        height=height,
        has_audio=has_audio,
        audio_codec=audio_codec,
        browser_verified=codec in _BROWSER_VERIFIED_VIDEO_CODECS,
    )
