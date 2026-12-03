from __future__ import annotations

"""
Temporal intelligence pipeline & deterministic context reducer (Issue #8 — contract §3).

Orchestration:
  1. Plan bounded temporal windows over the full asset duration (complete or
     EXPLICIT partial coverage when the per-job cap truncates the plan).
  2. Extract one bounded, re-encoded clip per window via FFmpeg (audio preserved).
  3. Run provider `analyze_window` per window with strict JSON schema validation;
     compute ABSOLUTE source timestamps SERVER-SIDE; enforce
     0 <= rel_start < rel_end <= window duration and abs_end <= asset duration.
     Invalid rows are rejected and never persisted; malformed responses fail the
     window (no raw-text fallback).
  4. Persist windows, observations, provenance (provider/model/source hash/
     prompt & processing versions) and honest job status:
     completed only when ALL planned windows processed validly; `partial` when
     some failed; `failed` when all failed.
  5. Deterministic reducer derives coarse activity intervals from validated
     observations (supporting IDs, min-support threshold, reviewer corrections).
     Playhead queries (`at_ms`) derive state from HISTORICAL observations only
     (start_ms <= at_ms) — no future evidence leaks into a historical playhead.
  6. Retry semantics: `retry_failed_windows` reprocesses ONLY windows whose
     recorded status is failed; completed windows are never re-sent.
"""

import json
from datetime import datetime, timezone
from typing import Callable
from uuid import UUID

from sqlmodel import Session, select

from app.config import get_settings
from app.models import (
    ContextCorrection,
    ContextStateSnapshot,
    MediaObservation,
    ProcessingJob,
    TemporalObservation,
    TemporalWindowRecord,
    VideoAsset,
)
from app.services.memory_engine import LocalSQLiteFTSMemoryEngine
from app.services.media_processor import _extract_single_frame  # reuse validated FFmpeg single-frame helper
from app.services.media_validator import MediaValidationError, validate_media_file
from app.services.procedure_profiles import (
    DEFAULT_PROFILE_ID,
    TEMPORAL_PROCESSING_VERSION,
    TEMPORAL_PROMPT_VERSION,
    get_profile,
)
from app.services.providers import GeminiMultimodalProvider, MultimodalInferenceProvider
from app.services.storage import get_absolute_path, _media_root
from app.services.temporal import (
    TemporalWindow,
    compute_source_sha256,
    extract_window_clip,
    plan_windows,
    validate_window_params,
    window_clip_relative_path,
)

REDUCER_VERSION = "1.0.0"
# Merge gap between same-activity observations considered part of one interval
STATE_MERGE_GAP_MS = 3000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt_ms(ms: int) -> str:
    total_sec = ms / 1000.0
    m = int(total_sec // 60)
    s = total_sec % 60
    return f"{m}:{s:05.2f}"


# ---------------------------------------------------------------------------
# Deterministic context reducer (contract §3 — coarse, non-clinical, honest)
# ---------------------------------------------------------------------------


def derive_context_states(
    observations: list[dict],
    corrections: list[dict],
    profile_id: str,
    profile_version: str,
    min_supporting: int,
    at_ms: int | None = None,
) -> list[dict]:
    """
    Deterministically derive coarse activity state intervals.

    - `observations`: dicts with id, start_ms, end_ms, activity_candidate, visibility.
      Only non-null activity candidates within the profile's allowed set are used
      (already enforced at validation time).
    - `corrections`: append-only reviewer events applied ON TOP of derived intervals
      (never silently overriding — each carries reason + actor + revision).
    - `at_ms`: when provided (historical playhead), only observations whose start
      occurred at or before at_ms are used — NO future evidence leaks backwards.

    Intervals with fewer than `min_supporting` observations are emitted as
    `uncertain` with an explicit reason (never as confident activity).
    """
    usable = []
    for obs in observations:
        activity = obs.get("activity_candidate")
        if not activity:
            continue
        if at_ms is not None and obs["start_ms"] > at_ms:
            continue  # historical playhead: exclude future evidence
        usable.append(obs)
    usable.sort(key=lambda o: (o["start_ms"], o["end_ms"]))

    # Group consecutive same-activity observations within the merge gap
    grouped: list[list[dict]] = []
    for obs in usable:
        if grouped:
            last_group = grouped[-1]
            last = last_group[-1]
            same_activity = last["activity_candidate"] == obs["activity_candidate"]
            within_gap = obs["start_ms"] - last["end_ms"] <= STATE_MERGE_GAP_MS
            if same_activity and within_gap:
                last_group.append(obs)
                continue
        grouped.append([obs])

    derived: list[dict] = []
    for group in grouped:
        activity = group[0]["activity_candidate"]
        start = min(o["start_ms"] for o in group)
        end = max(o["end_ms"] for o in group)
        support_ids = [o["id"] for o in group]
        if len(group) >= min_supporting:
            derived.append(
                {
                    "activity": activity,
                    "start_ms": start,
                    "end_ms": end,
                    "supporting_observation_ids": support_ids,
                    "supporting_count": len(group),
                    "reason": (
                        f"{len(group)} validated observations support '{activity}' between "
                        f"{_fmt_ms(start)} and {_fmt_ms(end)}."
                    ),
                    "confidence": "derived",
                }
            )
        else:
            derived.append(
                {
                    # Keep the candidate label visible but explicitly qualified as
                    # uncertain (below min_supporting) — never presented as a
                    # confident derived activity.
                    "activity": activity,
                    "candidate_activity": activity,
                    "start_ms": start,
                    "end_ms": end,
                    "supporting_observation_ids": support_ids,
                    "supporting_count": len(group),
                    "reason": (
                        f"Only {len(group)} supporting observation(s) for '{activity}' — below the "
                        f"minimum of {min_supporting}; state is explicitly uncertain."
                    ),
                    "confidence": "uncertain",
                }
            )

    # Apply reviewer corrections ON TOP (each is an auditable append-only event)
    for corr in sorted(corrections, key=lambda c: c["revision"]):
        derived.append(
            {
                "activity": corr["corrected_activity"],
                "start_ms": corr["start_ms"],
                "end_ms": corr["end_ms"],
                "supporting_observation_ids": [],
                "supporting_count": 0,
                "reason": (
                    f"Reviewer correction (revision {corr['revision']}, actor {corr['actor']}): "
                    f"{corr['reason']}"
                ),
                "confidence": "reviewer_correction",
            }
        )

    derived.sort(key=lambda s: (s["start_ms"], s["end_ms"]))
    for state in derived:
        state.setdefault("profile_id", profile_id)
        state.setdefault("profile_version", profile_version)
    return derived


def _state_at(states: list[dict], at_ms: int) -> dict | None:
    """Pick the latest state interval covering at_ms (start <= at_ms <= end)."""
    covering = [s for s in states if s["start_ms"] <= at_ms <= s["end_ms"]]
    if covering:
        return max(covering, key=lambda s: (s["start_ms"], s["confidence"] == "reviewer_correction"))
    # Between intervals: fall back to the most recent state that STARTED at/before at_ms
    started = [s for s in states if s["start_ms"] <= at_ms]
    if started:
        return max(started, key=lambda s: s["start_ms"])
    return None


# ---------------------------------------------------------------------------
# Temporal pipeline orchestration
# ---------------------------------------------------------------------------


def _job_unsupported_or_failed(session: Session, job: ProcessingJob, asset: VideoAsset, message: str, unsupported: bool) -> None:
    job.status = "unsupported" if unsupported else "failed"
    job.current_step = job.status
    job.progress_percent = 0
    job.error_message = message
    job.ai_inference_status = "skipped"
    job.completed_at = _now()
    job.updated_at = _now()
    session.add(job)
    session.commit()


def _ensure_source_sha256(session: Session, asset: VideoAsset) -> str:
    if asset.source_sha256:
        return asset.source_sha256
    source_path = get_absolute_path(asset.relative_path)
    sha = compute_source_sha256(source_path)
    asset.source_sha256 = sha
    asset.updated_at = _now()
    session.add(asset)
    session.commit()
    return sha


def run_temporal_pipeline(
    job_id: UUID,
    session_factory: Callable[[], Session],
    provider: MultimodalInferenceProvider | None = None,
    only_window_ids: set[UUID] | None = None,
) -> None:
    """
    Execute (or selectively retry) the temporal pipeline for one ProcessingJob.

    `only_window_ids`: when provided, ONLY those window records are (re)processed
    (contract §3: retry only failed work); all other windows keep their recorded
    status and are never re-sent to the provider.
    """
    inference_provider = provider or GeminiMultimodalProvider()

    with session_factory() as session:
        job = session.get(ProcessingJob, job_id)
        if not job or job.mode != "temporal":
            return
        asset = session.get(VideoAsset, job.asset_id)
        if not asset or asset.case_id != job.case_id:
            _job_unsupported_or_failed(session, job, asset, "Source video asset not found for this case.", False)
            return
        if asset.status == "failed":
            _job_unsupported_or_failed(
                session,
                job,
                asset,
                f"Recording failed media validation and cannot be processed. Reason: {asset.error_message or 'corrupt or unreadable video'}",
                True,
            )
            return

        source_path = get_absolute_path(asset.relative_path)
        if not source_path.is_file():
            _job_unsupported_or_failed(session, job, asset, "Source video file is missing from local storage.", False)
            return

        job.status = "running"
        job.current_step = "planning_windows"
        job.progress_percent = 5
        job.started_at = job.started_at or _now()
        job.updated_at = _now()
        session.add(job)
        session.commit()

        try:
            media_info = validate_media_file(source_path)
        except MediaValidationError as exc:
            _job_unsupported_or_failed(session, job, asset, str(exc), True)
            return

        duration_ms = int(round(media_info.duration_seconds * 1000))
        sha = _ensure_source_sha256(session, asset)
        profile = get_profile(job.profile_id)

        # Plan windows (idempotent per job: reuse existing records on retry)
        existing_windows = session.exec(
            select(TemporalWindowRecord)
            .where(TemporalWindowRecord.job_id == job.id)
            .order_by(TemporalWindowRecord.ordinal)
        ).all()

        if existing_windows and only_window_ids is not None:
            window_records = [w for w in existing_windows if w.id in only_window_ids]
        elif existing_windows:
            window_records = list(existing_windows)
        else:
            window_ms, overlap_ms, sample_fps = validate_window_params(
                duration_ms, job.window_ms, job.overlap_ms, job.window_sample_fps
            )
            plan = plan_windows(
                duration_ms=duration_ms,
                asset_id=job.asset_id,
                job_id=job.id,
                source_sha256=sha,
                window_ms=window_ms,
                overlap_ms=overlap_ms,
                sample_fps=sample_fps,
            )
            window_records = []
            for w in plan.windows:
                rec = TemporalWindowRecord(
                    case_id=job.case_id,
                    asset_id=job.asset_id,
                    job_id=job.id,
                    ordinal=w.ordinal,
                    start_ms=w.start_ms,
                    end_ms=w.end_ms,
                    status="pending",
                    provider=inference_provider.name,
                    prompt_version=TEMPORAL_PROMPT_VERSION,
                    processing_version=TEMPORAL_PROCESSING_VERSION,
                )
                session.add(rec)
                window_records.append(rec)
            session.commit()
            for rec in window_records:
                session.refresh(rec)

            job.windows_total = len(window_records)
            job.coverage_status = plan.coverage_status
            job.coverage_note = plan.truncation_note or None
            job.prompt_version = TEMPORAL_PROMPT_VERSION
            job.processing_version = TEMPORAL_PROCESSING_VERSION
            job.source_sha256 = sha
            job.updated_at = _now()
            session.add(job)
            session.commit()

        # Process each target window
        total_targets = len(window_records) or 1
        done_count = 0
        fail_count = 0
        all_obs_ids: list[UUID] = []

        for idx, win_rec in enumerate(window_records):
            job.current_step = f"window_{win_rec.ordinal}"
            job.progress_percent = 10 + int(((idx) / total_targets) * 70)
            job.updated_at = _now()
            session.add(job)
            session.commit()

            tw = TemporalWindow(
                ordinal=win_rec.ordinal,
                start_ms=win_rec.start_ms,
                end_ms=win_rec.end_ms,
                asset_id=job.asset_id,
                job_id=job.id,
                source_sha256=sha,
            )

            # Idempotency on retry: clear previous observations for this window
            old_obs = session.exec(
                select(TemporalObservation).where(TemporalObservation.window_id == win_rec.id)
            ).all()
            for o in old_obs:
                session.delete(o)
            session.commit()

            clip_rel = win_rec.clip_relative_path or window_clip_relative_path(
                job.case_id, job.asset_id, job.id, tw
            )
            clip_abs = get_absolute_path(clip_rel)
            clip_bytes = None
            if clip_abs.is_file() and clip_abs.stat().st_size > 1024:
                clip_bytes = clip_abs.read_bytes()
            else:
                extracted = extract_window_clip(
                    source_path,
                    tw,
                    out_dir=_media_root() / "derived" / str(job.case_id) / str(job.asset_id) / str(job.id) / "windows",
                    sample_fps=job.window_sample_fps,
                )
                # extract_window_clip returns (path|None, size_or_detail)
                clip_path, size_or_detail = extracted
                if clip_path is None:
                    win_rec.status = "failed"
                    win_rec.error_message = (
                        f"FFmpeg could not extract a valid clip for window {win_rec.ordinal} "
                        f"({win_rec.start_ms}-{win_rec.end_ms}ms): {size_or_detail}"
                    )
                    win_rec.updated_at = _now()
                    session.add(win_rec)
                    session.commit()
                    fail_count += 1
                    continue
                clip_rel = window_clip_relative_path(job.case_id, job.asset_id, job.id, tw)
                clip_bytes = clip_path.read_bytes()

            win_rec.clip_relative_path = clip_rel

            # Provider inference for this window (or honest offline failure)
            if not inference_provider.is_configured() and getattr(inference_provider, "_client_factory", None) is None:
                win_rec.status = "failed"
                win_rec.error_message = "GEMINI_API_KEY is not configured; temporal AI inference unavailable."
                win_rec.provider = inference_provider.name
                win_rec.updated_at = _now()
                session.add(win_rec)
                session.commit()
                fail_count += 1
                continue

            result = inference_provider.analyze_window(
                window=tw,
                clip_media_bytes=clip_bytes,
                allowed_activities=profile.allowed_activities,
                window_duration_ms=tw.duration_ms,
                sample_fps=job.window_sample_fps,
            )

            win_rec.provider = result.provider
            win_rec.model = result.model_name
            win_rec.prompt_version = TEMPORAL_PROMPT_VERSION
            win_rec.processing_version = TEMPORAL_PROCESSING_VERSION

            if result.status != "completed":
                win_rec.status = "failed"
                win_rec.error_message = result.message
                win_rec.updated_at = _now()
                session.add(win_rec)
                session.commit()
                fail_count += 1
                continue

            # Server-side absolute time computation + bounds validation (contract §3)
            persisted = 0
            rejected: list[str] = []
            obs_ordinal = 0
            for draft in result.observations:
                if draft.relative_start_ms < 0 or draft.relative_end_ms <= draft.relative_start_ms:
                    rejected.append(
                        f"observation[{obs_ordinal}]: invalid relative offsets "
                        f"{draft.relative_start_ms}-{draft.relative_end_ms}; rejected"
                    )
                    obs_ordinal += 1
                    continue
                if draft.relative_end_ms > tw.duration_ms:
                    rejected.append(
                        f"observation[{obs_ordinal}]: relative_end_ms {draft.relative_end_ms} exceeds "
                        f"window duration {tw.duration_ms}; rejected"
                    )
                    obs_ordinal += 1
                    continue
                abs_start = tw.start_ms + draft.relative_start_ms
                abs_end = tw.start_ms + draft.relative_end_ms
                if abs_end > duration_ms:
                    abs_end = duration_ms
                if abs_start >= abs_end:
                    rejected.append(f"observation[{obs_ordinal}]: empty absolute interval; rejected")
                    obs_ordinal += 1
                    continue

                session.add(
                    TemporalObservation(
                        case_id=job.case_id,
                        asset_id=job.asset_id,
                        job_id=job.id,
                        window_id=win_rec.id,
                        ordinal=obs_ordinal,
                        start_ms=abs_start,
                        end_ms=abs_end,
                        description=draft.description,
                        visible_instruments_json=json.dumps(draft.visible_instruments),
                        visible_actions_json=json.dumps(draft.visible_actions),
                        visibility=draft.visibility,
                        uncertainty_note=draft.uncertainty_note or None,
                        activity_candidate=draft.activity_candidate,
                        provider=result.provider,
                        model=result.model_name,
                        source_sha256=sha,
                        prompt_version=TEMPORAL_PROMPT_VERSION,
                        processing_version=TEMPORAL_PROCESSING_VERSION,
                    )
                )
                persisted += 1
                obs_ordinal += 1

            session.commit()
            win_rec.status = "completed"
            win_rec.validation_notes = (
                json.dumps(result.validation_notes + rejected) if (result.validation_notes or rejected) else None
            )
            win_rec.updated_at = _now()
            session.add(win_rec)
            session.commit()
            done_count += 1

        # Final honest job status (contract §3: no completed unless ALL planned windows valid)
        completed_windows = session.exec(
            select(TemporalWindowRecord).where(
                TemporalWindowRecord.job_id == job.id,
                TemporalWindowRecord.status == "completed",
            )
        ).all()
        failed_windows = session.exec(
            select(TemporalWindowRecord).where(
                TemporalWindowRecord.job_id == job.id,
                TemporalWindowRecord.status == "failed",
            )
        ).all()

        job.windows_completed = len(completed_windows)
        job.windows_failed = len(failed_windows)
        if failed_windows and completed_windows:
            job.status = "partial"
        elif failed_windows and not completed_windows:
            job.status = "failed"
        else:
            job.status = "completed"
        job.current_step = job.status
        job.progress_percent = 100
        job.completed_at = _now()
        job.updated_at = _now()
        job.ai_inference_status = (
            "not_configured" if not inference_provider.is_configured() and getattr(inference_provider, "_client_factory", None) is None else "completed"
        )
        job.ai_inference_message = (
            f"Temporal inference: {job.windows_completed}/{job.windows_total} windows processed "
            f"({job.windows_failed} failed); coverage {job.coverage_status}."
        )
        session.add(job)
        session.commit()

        # Rebuild deterministic state snapshots for this job
        session.exec(
            __import__("sqlalchemy").text(
                "DELETE FROM contextstatesnapshot WHERE job_id = :jid"
            ).bindparams(jid=str(job.id))
        )
        session.commit()
        _build_state_snapshots(session, job, profile)
        _sync_media_observations(session, job, profile)

        # Refresh FTS5 evidence index
        LocalSQLiteFTSMemoryEngine(session).index(job.case_id, job.asset_id)


def _build_state_snapshots(session: Session, job: ProcessingJob, profile) -> None:
    obs_rows = session.exec(
        select(TemporalObservation).where(TemporalObservation.job_id == job.id)
    ).all()
    corrections = session.exec(
        select(ContextCorrection)
        .where(ContextCorrection.case_id == job.case_id, ContextCorrection.asset_id == job.asset_id)
        .order_by(ContextCorrection.revision)
    ).all()

    observations = [
        {
            "id": str(o.id),
            "start_ms": o.start_ms,
            "end_ms": o.end_ms,
            "activity_candidate": o.activity_candidate,
            "visibility": o.visibility,
        }
        for o in obs_rows
    ]
    corrections_dicts = [
        {
            "revision": c.revision,
            "start_ms": c.start_ms,
            "end_ms": c.end_ms,
            "corrected_activity": c.corrected_activity,
            "reason": c.reason,
            "actor": c.actor,
        }
        for c in corrections
    ]
    states = derive_context_states(
        observations=observations,
        corrections=corrections_dicts,
        profile_id=job.profile_id,
        profile_version=job.profile_version,
        min_supporting=profile.min_supporting,
    )
    for s in states:
        session.add(
            ContextStateSnapshot(
                case_id=job.case_id,
                asset_id=job.asset_id,
                job_id=job.id,
                activity=s["activity"],
                start_ms=s["start_ms"],
                end_ms=s["end_ms"],
                supporting_observation_ids=json.dumps(s["supporting_observation_ids"]),
                supporting_count=s["supporting_count"],
                reason=s["reason"],
                profile_id=s.get("profile_id", job.profile_id),
                profile_version=s.get("profile_version", job.profile_version),
                reducer_version=REDUCER_VERSION,
            )
        )
    session.commit()


def _sync_media_observations(session: Session, job: ProcessingJob, profile) -> None:
    """
    Mirror validated temporal observations into MediaObservation rows for the
    existing Evidence search / FTS5 indexing path (modality="ai_observation").
    Idempotent per job: previous mirrors for this job are replaced.
    """
    session.exec(
        __import__("sqlalchemy").text(
            "DELETE FROM mediaobservation WHERE job_id = :jid AND modality = 'ai_observation'"
        ).bindparams(jid=str(job.id))
    )
    session.commit()

    temporal_obs = session.exec(
        select(TemporalObservation).where(TemporalObservation.job_id == job.id)
    ).all()
    if not temporal_obs:
        return

    for o in temporal_obs:
        instruments = json.loads(o.visible_instruments_json or "[]")
        actions = json.loads(o.visible_actions_json or "[]")
        session.add(
            MediaObservation(
                case_id=o.case_id,
                asset_id=o.asset_id,
                job_id=o.job_id,
                modality="ai_observation",
                source_media_time_ms=o.start_ms,
                end_media_time_ms=o.end_ms,
                received_at=_now(),
                provider=o.provider,
                summary=o.description,
                metadata_json=json.dumps(
                    {
                        "model": o.model,
                        "model_generated": True,
                        "visibility": o.visibility,
                        "visible_instruments": instruments,
                        "visible_actions": actions,
                        "activity_candidate": o.activity_candidate,
                        "uncertainty_note": o.uncertainty_note,
                        "confidence_note": "model_relevance_is_not_clinical_truth",
                        "relevance_is_not_truth": True,
                        "source_sha256": o.source_sha256,
                        "prompt_version": o.prompt_version,
                        "processing_version": o.processing_version,
                        "pipeline": "temporal",
                    }
                ),
            )
        )
    session.commit()


def retry_failed_windows(
    job_id: UUID,
    session_factory: Callable[[], Session],
    provider: MultimodalInferenceProvider | None = None,
) -> int:
    """
    Reprocess ONLY failed windows of an existing temporal job (contract §3).
    Returns the number of windows re-attempted. Completed windows are untouched.
    """
    with session_factory() as session:
        job = session.get(ProcessingJob, job_id)
        if not job or job.mode != "temporal":
            return 0
        failed = session.exec(
            select(TemporalWindowRecord).where(
                TemporalWindowRecord.job_id == job.id,
                TemporalWindowRecord.status == "failed",
            )
        ).all()
        if not failed:
            return 0

    job.status = "running"
    job.current_step = "retrying_failed_windows"
    job.updated_at = _now()
    with session_factory() as s2:
        j2 = s2.get(ProcessingJob, job_id)
        j2.status = "running"
        j2.current_step = "retrying_failed_windows"
        j2.updated_at = _now()
        s2.add(j2)
        s2.commit()

    run_temporal_pipeline(
        job_id,
        session_factory,
        provider=provider,
        only_window_ids={w.id for w in failed},
    )
    return len(failed)
