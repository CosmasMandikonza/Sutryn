from __future__ import annotations

"""
Temporal window planning & bounded media extraction (Issue #8 — implementation contract §3).

A TemporalWindow is a bounded, source-time-anchored segment of a recording:
  - `TemporalWindowPlan.plan_windows()` covers the complete asset duration with
    configurable window length / overlap, emits ordinals in source order, and
    explicitly represents PARTIAL coverage when the bounded per-job window cap
    truncates planning (never implying all events were seen).
  - `extract_window_clip()` re-encodes a bounded clip via FFmpeg with source
    offset metadata implicit in the plan (start_ms), preserves audio when
    present, and never performs unbounded reads (`-t` bounded).

Engineering defaults (tunable per request, validated): 8 s windows, 2 s overlap,
2 FPS in-window sampling. The in-window temporal resolution is disclosed in
provider prompts and persisted metadata — never implying every event was seen.
"""

import hashlib
import subprocess
import shutil
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from app.services.storage import get_absolute_path, _media_root

# Engineering defaults (contract §3)
DEFAULT_WINDOW_MS = 8000
DEFAULT_OVERLAP_MS = 2000
DEFAULT_SAMPLE_FPS = 2.0
# Bounded per-job safety cap — exceeding this yields EXPLICIT partial coverage.
MAX_WINDOWS_PER_JOB = 60

# Request validation bounds
MIN_WINDOW_MS = 4000
MAX_WINDOW_MS = 20000
MIN_OVERLAP_MS = 0
MAX_OVERLAP_MS = 4000
MIN_SAMPLE_FPS = 0.5
MAX_SAMPLE_FPS = 4.0


@dataclass(frozen=True)
class TemporalWindow:
    """A single bounded source-time window (all times in source milliseconds)."""

    ordinal: int
    start_ms: int
    end_ms: int
    asset_id: UUID
    job_id: UUID
    source_sha256: str

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


@dataclass
class TemporalWindowPlan:
    windows: list[TemporalWindow]
    requested_window_count: int
    coverage_status: str  # complete | partial
    coverage_start_ms: int
    coverage_end_ms: int
    truncation_note: str = ""
    # ACTUAL uncovered gaps within [0, duration_ms] (empty when fully covered).
    gaps: list[list[int]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.gaps is None:
            self.gaps = []

    @property
    def is_partial(self) -> bool:
        return self.coverage_status != "complete"


def validate_window_params(
    duration_ms: int,
    window_ms: int = DEFAULT_WINDOW_MS,
    overlap_ms: int = DEFAULT_OVERLAP_MS,
    sample_fps: float = DEFAULT_SAMPLE_FPS,
) -> tuple[int, int, float]:
    """Clamp/validate request params against contract bounds. Returns validated triple."""
    window_ms = max(MIN_WINDOW_MS, min(MAX_WINDOW_MS, int(window_ms)))
    overlap_ms = max(MIN_OVERLAP_MS, min(MAX_OVERLAP_MS, int(overlap_ms)))
    # Overlap must be strictly smaller than the window
    overlap_ms = min(overlap_ms, window_ms // 2)
    sample_fps = max(MIN_SAMPLE_FPS, min(MAX_SAMPLE_FPS, float(sample_fps)))
    return window_ms, overlap_ms, sample_fps


def plan_windows(
    duration_ms: int,
    asset_id: UUID,
    job_id: UUID,
    source_sha256: str,
    window_ms: int = DEFAULT_WINDOW_MS,
    overlap_ms: int = DEFAULT_OVERLAP_MS,
    sample_fps: float = DEFAULT_SAMPLE_FPS,
) -> TemporalWindowPlan:
    """
    Plan bounded temporal windows covering [0, duration_ms].

    Stride = window_ms - overlap_ms. The final window is clipped to duration_ms.
    If more than MAX_WINDOWS_PER_JOB windows would be required, the stride is
    extended to fit the cap and the plan is explicitly marked PARTIAL with a
    truncation note (reduced temporal resolution, not silent omission).
    """
    window_ms, overlap_ms, sample_fps = validate_window_params(duration_ms, window_ms, overlap_ms, sample_fps)

    if duration_ms <= 0:
        return TemporalWindowPlan(
            windows=[],
            requested_window_count=0,
            coverage_status="complete",
            coverage_start_ms=0,
            coverage_end_ms=0,
            truncation_note="Recording duration is zero; nothing to plan.",
        )

    stride = window_ms - overlap_ms
    required_count = max(1, -(-duration_ms // stride))  # ceil division

    truncation_note = ""
    if required_count > MAX_WINDOWS_PER_JOB:
        stride = max(stride, -(-duration_ms // MAX_WINDOWS_PER_JOB))  # ceil: extend stride to fit cap
        required_count = max(1, -(-duration_ms // stride))
        truncation_note = (
            f"Recording requires more than the per-job cap of {MAX_WINDOWS_PER_JOB} windows at "
            f"{window_ms / 1000:.0f}s/{overlap_ms / 1000:.0f}s overlap; stride was extended to "
            f"{stride / 1000:.1f}s so temporal resolution is REDUCED and some short events may be missed."
        )

    windows: list[TemporalWindow] = []
    start = 0
    ordinal = 0
    while start < duration_ms and ordinal < required_count:
        end = min(duration_ms, start + window_ms)
        windows.append(
            TemporalWindow(
                ordinal=ordinal,
                start_ms=start,
                end_ms=end,
                asset_id=asset_id,
                job_id=job_id,
                source_sha256=source_sha256,
            )
        )
        ordinal += 1
        start += stride

    # Coverage honesty (contract review d6596e3 correction 4): when the cap forces
    # the stride past the window length, windows become DISJOINT and genuine gaps
    # appear. Report the ACTUAL union of sampled intervals + the uncovered gaps —
    # never the nominal duration as if fully covered.
    gaps: list[list[int]] = []
    prev_end = 0
    for w in windows:
        if w.start_ms > prev_end:
            gaps.append([prev_end, w.start_ms])
        prev_end = max(prev_end, w.end_ms)
    if prev_end < duration_ms:
        gaps.append([prev_end, duration_ms])

    coverage_status = "complete" if (not truncation_note and not gaps) else "partial"
    if gaps and not truncation_note:
        truncation_note = (
            f"Window configuration leaves {len(gaps)} uncovered gap(s) "
            + ", ".join(f"[{g[0]}-{g[1]}ms]" for g in gaps[:5])
            + "; events inside gaps are NOT observed."
        )
    elif gaps and truncation_note:
        truncation_note += (
            f" Additionally {len(gaps)} uncovered gap(s) exist: "
            + ", ".join(f"[{g[0]}-{g[1]}ms]" for g in gaps[:5])
            + "."
        )

    return TemporalWindowPlan(
        windows=windows,
        requested_window_count=required_count,
        coverage_status=coverage_status,
        coverage_start_ms=0,
        coverage_end_ms=duration_ms,
        truncation_note=truncation_note,
        gaps=gaps,
    )


def compute_source_sha256(file_path: Path, chunk_size: int = 1 << 20) -> str:
    """Streamed SHA-256 of the stored source recording (bounded memory)."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _ffmpeg_path() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        raise RuntimeError("ffmpeg is not installed or not on PATH.")
    return path


def extract_window_clip(
    source_path: Path,
    window: TemporalWindow,
    out_dir: Path,
    sample_fps: float = DEFAULT_SAMPLE_FPS,
    target_height: int = 480,
) -> tuple[Path, int] | None:
    """
    Extract a bounded, re-encoded clip for one temporal window.

    - Source offset is anchored by `-ss window.start_s -t duration_s` (bounded read).
    - In-window temporal sampling at `sample_fps` (disclosed resolution).
    - Audio is preserved when present (`-map 0:a?`), re-encoded to AAC.

    Returns (clip_path, bytes_written) or None on failure.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    # SHORT filename: window start/end live in TemporalWindowRecord; long names
    # (ordinal+timestamps) hit the Windows 260-char MAX_PATH limit inside deeply
    # nested media/derived/<uuid>/<uuid>/<uuid>/windows trees (contract defect fix).
    out_path = out_dir / f"w{window.ordinal:03d}.mp4"
    dur_s = window.duration_ms / 1000.0
    start_s = window.start_ms / 1000.0

    cmd = [
        _ffmpeg_path(),
        "-y",
        "-ss",
        f"{start_s:.3f}",
        "-t",
        f"{dur_s:.3f}",
        "-i",
        str(source_path),
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-vf",
        f"fps={sample_fps},scale=-2:{target_height}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "28",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "64k",
        "-movflags",
        "+faststart",
        str(out_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return None, "FFmpeg timed out after 60s"
    # Validity: FFmpeg succeeded and produced a readable, non-empty MP4 container.
    # (Highly compressible static synthetic content can legitimately be < 1 KB,
    # so a low threshold is used; real failures are returncode != 0 or empty file.)
    exists = out_path.is_file()
    size = out_path.stat().st_size if exists else -1
    if proc.returncode != 0 or not exists or size == 0:
        stderr_tail = (proc.stderr or "")[-300:].strip()
        try:
            out_path.unlink(missing_ok=True)
        except OSError:
            pass
        return None, (
            f"FFmpeg rc={proc.returncode}, exists={exists}, size={size}, "
            f"path_len={len(str(out_path))}; stderr tail: {stderr_tail or 'none'}"
        )
    return out_path, size


def window_clip_relative_path(case_id: UUID, asset_id: UUID, job_id: UUID, window: TemporalWindow) -> str:
    # SHORT filename matching extract_window_clip (Windows MAX_PATH safety)
    rel = f"derived/{case_id}/{asset_id}/{job_id}/windows/w{window.ordinal:03d}.mp4"
    return rel


__all__ = [
    "TemporalWindow",
    "TemporalWindowPlan",
    "plan_windows",
    "validate_window_params",
    "compute_source_sha256",
    "extract_window_clip",
    "window_clip_relative_path",
    "DEFAULT_WINDOW_MS",
    "DEFAULT_OVERLAP_MS",
    "DEFAULT_SAMPLE_FPS",
    "MAX_WINDOWS_PER_JOB",
]
