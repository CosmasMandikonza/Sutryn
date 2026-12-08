from __future__ import annotations

"""
Deterministic prerecorded-video preprocessing pipeline (Issue #6 / SUT-05).

Pipeline stages (all persisted to SQLite on ProcessingJob + MediaObservation):
  1. Validate source asset exists, passed media validation, and file is on disk.
  2. Probe source media with FFprobe (exact duration, resolution, codec, audio stream).
  3. Deterministically sample real JPEG frames via FFmpeg at bounded sampling_fps
     (capped by max_frames), preserving exact original `source_media_time_ms` and
     distinct wall-clock `received_at`.
  4. Detect audio stream:
       - If present: extract 16 kHz mono PCM WAV ready for future STT/Gemini audio.
       - If absent: record explicit `no_audio` observation — NEVER invent speech.
  5. Fan out extracted frames through FrameFanoutDispatcher (single-producer,
     zero duplicate delivery per sink) to:
       - inference_sink (MultimodalInferenceProvider — reports `not_configured` when
         GEMINI_API_KEY is absent; never pretends FFmpeg preprocessing is AI understanding)
       - memory_sink (prepares Issue #7 source-linked indexing)
  6. Persist observations and final truthful job status.
"""

import json
import math
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from uuid import UUID

from sqlmodel import Session

from app.evidence import EVIDENCE_DETERMINISTIC, classify_provider
from app.models import MediaObservation, ProcessingJob, VideoAsset
from app.services.media_validator import MediaValidationError, validate_media_file
from app.services.memory_engine import LocalSQLiteFTSMemoryEngine
from app.services.providers import (
    FrameEnvelope,
    FrameFanoutDispatcher,
    GeminiMultimodalProvider,
    MultimodalInferenceProvider,
)
from app.services.storage import _media_root, get_absolute_path


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ffmpeg_path() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        raise RuntimeError(
            "ffmpeg is not installed or not on PATH. "
            "Install FFmpeg to enable frame and audio extraction."
        )
    return path


def _format_ms(ms: int) -> str:
    total_sec = ms / 1000.0
    m = int(total_sec // 60)
    s = total_sec % 60
    return f"{m}:{s:05.2f}"


def compute_sample_timestamps_ms(
    duration_seconds: float,
    sampling_fps: float,
    max_frames: int,
) -> list[int]:
    """
    Compute deterministic source timestamps (in milliseconds) for a recording.

    Changing sampling_fps changes which points are sampled, NEVER the underlying
    source playback clock. Always returns at least `[0]` for any positive duration,
    strictly bounded by `max_frames` and `< duration_ms` (except `[0]`).
    """
    duration_ms = max(0, int(round(duration_seconds * 1000)))
    if duration_ms <= 0 or sampling_fps <= 0 or max_frames <= 0:
        return []

    step_ms = max(100, int(round(1000.0 / sampling_fps)))
    timestamps: list[int] = []
    t_ms = 0
    while t_ms < duration_ms and len(timestamps) < max_frames:
        timestamps.append(t_ms)
        t_ms += step_ms
    return timestamps


def _derived_dir(case_id: UUID, asset_id: UUID, job_id: UUID) -> Path:
    d = _media_root() / "derived" / str(case_id) / str(asset_id) / str(job_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _extract_single_frame(
    ffmpeg: str,
    source_path: Path,
    timestamp_ms: int,
    dest_path: Path,
) -> bool:
    """Extract one JPEG frame at exact source timestamp `timestamp_ms`."""
    sec = f"{timestamp_ms / 1000.0:.3f}"
    proc = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-ss",
            sec,
            "-i",
            str(source_path),
            "-frames:v",
            "1",
            "-q:v",
            "3",
            str(dest_path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    return proc.returncode == 0 and dest_path.is_file() and dest_path.stat().st_size > 0


_PTS_TIME_RE = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")
_MEAN_LUMA_RE = re.compile(r"mean:\[(\d+)")


def _detect_scene_transitions(
    ffmpeg: str,
    source_path: Path,
    threshold: float = 0.30,
    max_events: int = 24,
) -> list[tuple[int, int | None]]:
    """
    Detect real visual scene transitions directly from decoded video pixels via
    FFmpeg's `select='gt(scene,<threshold>)',showinfo` filter.

    Returns list of `(source_media_time_ms, mean_luma_y)` tuples sorted by time.
    Purely pixel-derived — never uses filenames or hardcoded timestamps.
    """
    proc = subprocess.run(
        [
            ffmpeg,
            "-i",
            str(source_path),
            "-vf",
            f"select='gt(scene,{threshold})',showinfo",
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    events: list[tuple[int, int | None]] = []
    seen_ms: set[int] = set()
    for line in proc.stderr.splitlines():
        if "pts_time:" not in line:
            continue
        m_pts = _PTS_TIME_RE.search(line)
        if not m_pts:
            continue
        ts_ms = int(round(float(m_pts.group(1)) * 1000))
        if ts_ms in seen_ms:
            continue
        seen_ms.add(ts_ms)
        m_luma = _MEAN_LUMA_RE.search(line)
        mean_y = int(m_luma.group(1)) if m_luma else None
        events.append((ts_ms, mean_y))
        if len(events) >= max_events:
            break
    return sorted(events, key=lambda item: item[0])


def _extract_audio_wav(
    ffmpeg: str,
    source_path: Path,
    dest_wav: Path,
) -> bool:
    """Extract mono 16 kHz PCM WAV from source video when an audio track is present."""
    proc = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-i",
            str(source_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-acodec",
            "pcm_s16le",
            str(dest_wav),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    return proc.returncode == 0 and dest_wav.is_file() and dest_wav.stat().st_size > 44


def run_processing_job(
    job_id: UUID,
    session_factory: Callable[[], Session],
    provider: MultimodalInferenceProvider | None = None,
) -> None:
    """
    Execute a persisted ProcessingJob end-to-end using real FFmpeg/FFprobe.

    Safe to run inside FastAPI BackgroundTasks or directly in automated tests.
    Never leaves a job stuck in `running`: all exceptions transition the job to
    `failed` or `unsupported` with a clear error message.
    """
    inference_provider = provider or GeminiMultimodalProvider()

    with session_factory() as session:
        job = session.get(ProcessingJob, job_id)
        if not job:
            return

        asset = session.get(VideoAsset, job.asset_id)
        if not asset or asset.case_id != job.case_id:
            job.status = "failed"
            job.current_step = "failed"
            job.error_message = "Source video asset not found for this case."
            job.completed_at = _now()
            job.updated_at = _now()
            session.add(job)
            session.commit()
            return

        if asset.status == "failed":
            job.status = "unsupported"
            job.current_step = "unsupported"
            job.progress_percent = 0
            job.error_message = (
                "Source recording failed FFprobe media validation and cannot be processed. "
                f"Reason: {asset.error_message or 'corrupt or unreadable video'}"
            )
            job.ai_inference_status = "skipped"
            job.ai_inference_message = "Skipped because source media failed validation."
            job.completed_at = _now()
            job.updated_at = _now()
            session.add(job)
            session.commit()
            return

        source_path = get_absolute_path(asset.relative_path)
        if not source_path.is_file():
            job.status = "failed"
            job.current_step = "failed"
            job.error_message = "Source video file is missing from local storage."
            job.completed_at = _now()
            job.updated_at = _now()
            session.add(job)
            session.commit()
            return

        # Transition: running -> probing
        job.status = "running"
        job.current_step = "probing"
        job.progress_percent = 10
        job.started_at = _now()
        job.updated_at = _now()
        session.add(job)
        session.commit()

        try:
            ffmpeg = _ffmpeg_path()
            media_info = validate_media_file(source_path)
        except (MediaValidationError, RuntimeError) as exc:
            job.status = "unsupported" if isinstance(exc, MediaValidationError) else "failed"
            job.current_step = job.status
            job.error_message = str(exc)
            job.ai_inference_status = "skipped"
            job.completed_at = _now()
            job.updated_at = _now()
            session.add(job)
            session.commit()
            return

        duration_ms = int(round(media_info.duration_seconds * 1000))
        timestamps_ms = compute_sample_timestamps_ms(
            duration_seconds=media_info.duration_seconds,
            sampling_fps=job.sampling_fps,
            max_frames=job.max_frames,
        )
        if not timestamps_ms:
            job.status = "unsupported"
            job.current_step = "unsupported"
            job.error_message = "Recording duration is too short to sample frames."
            job.completed_at = _now()
            job.updated_at = _now()
            session.add(job)
            session.commit()
            return

        # Stage 2: Extract real frames via FFmpeg
        job.current_step = "extracting_frames"
        job.progress_percent = 20
        job.has_audio = media_info.has_audio
        job.updated_at = _now()
        session.add(job)
        session.commit()

        out_dir = _derived_dir(job.case_id, job.asset_id, job.id)
        step_ms = max(100, int(round(1000.0 / job.sampling_fps)))
        extracted_envelopes: list[FrameEnvelope] = []

        try:
            total_targets = len(timestamps_ms)
            for idx, ts_ms in enumerate(timestamps_ms):
                fname = f"frame_{idx:04d}_{ts_ms}ms.jpg"
                dest_jpg = out_dir / fname
                ok = _extract_single_frame(ffmpeg, source_path, ts_ms, dest_jpg)
                if not ok:
                    continue

                rel_path = f"derived/{job.case_id}/{job.asset_id}/{job.id}/{fname}"
                end_ms = min(duration_ms, ts_ms + step_ms)
                received = _now()

                obs = MediaObservation(
                    case_id=job.case_id,
                    asset_id=job.asset_id,
                    job_id=job.id,
                    modality="video_frame",
                    source_media_time_ms=ts_ms,
                    end_media_time_ms=end_ms,
                    received_at=received,
                    frame_index=idx,
                    artifact_relative_path=rel_path,
                    width=media_info.width,
                    height=media_info.height,
                    provider="ffmpeg_preprocessor",
                    evidence_kind=EVIDENCE_DETERMINISTIC,
                    summary=(
                        f"Extracted source frame #{idx + 1} at {_format_ms(ts_ms)} "
                        f"({media_info.width}×{media_info.height}, {media_info.video_codec})"
                    ),
                    metadata_json=json.dumps(
                        {
                            "video_codec": media_info.video_codec,
                            "sampling_fps": job.sampling_fps,
                            "duration_ms": duration_ms,
                            "browser_verified": media_info.browser_verified,
                        }
                    ),
                )
                session.add(obs)
                extracted_envelopes.append(
                    FrameEnvelope(
                        case_id=job.case_id,
                        asset_id=job.asset_id,
                        job_id=job.id,
                        frame_index=idx,
                        source_media_time_ms=ts_ms,
                        end_media_time_ms=end_ms,
                        received_at=received,
                        artifact_relative_path=rel_path,
                        width=media_info.width,
                        height=media_info.height,
                    )
                )

                # Real measured progress across 20% -> 70%
                job.frames_extracted = len(extracted_envelopes)
                job.progress_percent = 20 + int(math.floor(((idx + 1) / total_targets) * 50))
                job.updated_at = _now()
                session.add(job)
                session.commit()

            if not extracted_envelopes:
                job.status = "failed"
                job.current_step = "failed"
                job.error_message = "FFmpeg could not extract any decodable frames from this file."
                job.completed_at = _now()
                job.updated_at = _now()
                session.add(job)
                session.commit()
                return

            # Stage 2b: Deterministic pixel scene-transition detection (content-derived)
            scene_events = _detect_scene_transitions(ffmpeg, source_path)
            for s_idx, (s_ms, mean_y) in enumerate(scene_events):
                scene_fname = f"scene_{s_idx:03d}_{s_ms}ms.jpg"
                scene_jpg = out_dir / scene_fname
                scene_rel: str | None = None
                if _extract_single_frame(ffmpeg, source_path, s_ms, scene_jpg):
                    scene_rel = f"derived/{job.case_id}/{job.asset_id}/{job.id}/{scene_fname}"
                if mean_y is not None:
                    luma_band = "bright high-luminance" if mean_y >= 150 else ("dark low-luminance" if mean_y <= 80 else "mid-luminance")
                    luma_note = f"into a {luma_band} visual field (measured mean luma Y={mean_y})"
                else:
                    luma_note = "(pixel luminance change)"
                session.add(
                    MediaObservation(
                        case_id=job.case_id,
                        asset_id=job.asset_id,
                        job_id=job.id,
                        modality="scene_event",
                        source_media_time_ms=s_ms,
                        end_media_time_ms=min(duration_ms, s_ms + step_ms),
                        received_at=_now(),
                        frame_index=s_idx,
                        artifact_relative_path=scene_rel,
                        width=media_info.width,
                        height=media_info.height,
                        provider="ffmpeg_scene_detector",
                        evidence_kind=EVIDENCE_DETERMINISTIC,
                        summary=(
                            f"Visual scene transition detected at {_format_ms(s_ms)} {luma_note}. "
                            "Deterministic FFmpeg pixel-change event (not clinical interpretation)."
                        ),
                        metadata_json=json.dumps(
                            {
                                "scene_threshold": 0.30,
                                "mean_luma_y": mean_y,
                                "model_generated": False,
                                "uncertainty_note": "Pixel-level visual transition only; does not identify clinical phase.",
                            }
                        ),
                    )
                )
            session.commit()

            # Stage 3: Audio detection & extraction (never fabricate transcripts)
            job.current_step = "extracting_audio"
            job.progress_percent = 75
            job.updated_at = _now()
            session.add(job)
            session.commit()

            audio_rel: str | None = None
            if media_info.has_audio:
                dest_wav = out_dir / "audio_16khz_mono.wav"
                audio_ok = _extract_audio_wav(ffmpeg, source_path, dest_wav)
                if audio_ok:
                    audio_rel = f"derived/{job.case_id}/{job.asset_id}/{job.id}/audio_16khz_mono.wav"
                    job.audio_extracted = True
                    job.audio_relative_path = audio_rel
                    job.audio_duration_seconds = media_info.duration_seconds
                    job.transcript_status = "audio_extracted_no_stt_provider"
                    audio_summary = (
                        f"Audio track detected ({media_info.audio_codec or 'unknown'}) and extracted "
                        "to 16 kHz mono PCM WAV. No speech-to-text provider configured — transcript unavailable."
                    )
                else:
                    job.audio_extracted = False
                    job.transcript_status = "failed"
                    audio_summary = (
                        f"Audio track declared ({media_info.audio_codec or 'unknown'}), "
                        "but FFmpeg PCM extraction failed."
                    )
            else:
                job.audio_extracted = False
                job.transcript_status = "no_audio"
                audio_summary = (
                    "No audio stream detected in source recording. "
                    "Transcript is empty/unavailable (never fabricated)."
                )

            session.add(
                MediaObservation(
                    case_id=job.case_id,
                    asset_id=job.asset_id,
                    job_id=job.id,
                    modality="audio_track",
                    source_media_time_ms=0,
                    end_media_time_ms=duration_ms,
                    received_at=_now(),
                    artifact_relative_path=audio_rel,
                    provider="ffmpeg_preprocessor",
                    evidence_kind=EVIDENCE_DETERMINISTIC,
                    summary=audio_summary,
                    metadata_json=json.dumps(
                        {
                            "has_audio": media_info.has_audio,
                            "audio_codec": media_info.audio_codec,
                            "audio_extracted": job.audio_extracted,
                            "transcript_status": job.transcript_status,
                        }
                    ),
                )
            )
            job.progress_percent = 85
            job.updated_at = _now()
            session.add(job)
            session.commit()

            # Stage 4: Single-producer fanout to inference & memory sinks
            job.current_step = "dispatching_sinks"
            job.progress_percent = 90
            job.updated_at = _now()
            session.add(job)
            session.commit()

            inference_frames: list[FrameEnvelope] = []
            memory_frames: list[FrameEnvelope] = []

            dispatcher = FrameFanoutDispatcher()
            dispatcher.register_sink("inference_sink", inference_frames.append)
            dispatcher.register_sink("memory_index_sink", memory_frames.append)

            for env in extracted_envelopes:
                dispatcher.emit(env)

            inference_result = inference_provider.analyze(
                frames=inference_frames,
                audio_relative_path=audio_rel,
            )

            job.ai_provider = inference_result.provider
            job.ai_inference_status = inference_result.status
            job.ai_inference_message = inference_result.message

            # Only persist AI observations if a real provider actually returned them
            frame_by_ts = {env.source_media_time_ms: env for env in extracted_envelopes}
            has_transcript_segments = False
            for ai_obs in inference_result.observations:
                if ai_obs.modality == "transcript_segment":
                    has_transcript_segments = True
                matched_env = frame_by_ts.get(ai_obs.source_media_time_ms)
                session.add(
                    MediaObservation(
                        case_id=job.case_id,
                        asset_id=job.asset_id,
                        job_id=job.id,
                        modality=ai_obs.modality,
                        source_media_time_ms=ai_obs.source_media_time_ms,
                        end_media_time_ms=ai_obs.end_media_time_ms,
                        received_at=_now(),
                        artifact_relative_path=matched_env.artifact_relative_path if matched_env else None,
                        width=matched_env.width if matched_env else media_info.width,
                        height=matched_env.height if matched_env else media_info.height,
                        provider=inference_result.provider,
                        evidence_kind=getattr(inference_result, "evidence_kind", None) or classify_provider(inference_result.provider),
                        summary=ai_obs.summary,
                        metadata_json=json.dumps(
                            {
                                "model": ai_obs.model_name or inference_result.model_name or inference_result.provider,
                                "model_generated": True,
                                "visible_instruments": ai_obs.visible_instruments,
                                "visible_actions": ai_obs.visible_actions,
                                "anatomical_context": ai_obs.anatomical_context,
                                "supported_event_label": ai_obs.supported_event_label,
                                "uncertainty_note": ai_obs.uncertainty_note,
                                "confidence_note": ai_obs.confidence_note,
                                "relevance_is_not_truth": True,
                                "fanout_stats": dispatcher.stats(),
                            }
                        ),
                    )
                )

            if has_transcript_segments:
                job.transcript_status = "transcribed"

            job.status = "completed"
            job.current_step = "completed"
            job.progress_percent = 100
            job.completed_at = _now()
            job.updated_at = _now()
            session.add(job)
            session.commit()

            # Stage 5: Update case-scoped SQLite FTS5 evidence index for this asset
            LocalSQLiteFTSMemoryEngine(session).index(job.case_id, job.asset_id)

        except Exception as exc:
            job.status = "failed"
            job.current_step = "failed"
            job.error_message = f"Processing error: {exc}"
            job.ai_inference_status = "skipped"
            job.completed_at = _now()
            job.updated_at = _now()
            session.add(job)
            session.commit()
