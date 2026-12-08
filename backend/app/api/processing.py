from __future__ import annotations

"""
Multimodal media processing & observation endpoints (Issue #6 / SUT-05).

All queries and mutations are strictly scoped to `case_id` so observations and
processing jobs from Case A can never be read or triggered through Case B.
"""

from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlmodel import Session, select

from app.config import get_settings
from app.db import get_session
from app.models import (
    Case,
    ContextCorrection,
    ContextStateSnapshot,
    MediaObservation,
    ProcessingJob,
    TemporalObservation,
    TemporalWindowRecord,
    VideoAsset,
)
from app.schemas import (
    ContextAtResponse,
    ContextCorrectionRead,
    ContextCorrectionRequest,
    ContextObservationRead,
    ContextStateRead,
    ContextTimelineResponse,
    ContextWindowRead,
    MediaObservationRead,
    ProcessingJobRead,
    ProcessingRequest,
)
from app.services.context_pipeline import (
    derive_context_states,
    retry_failed_windows,
    run_temporal_pipeline,
)
from app.services.procedure_profiles import DEFAULT_PROFILE_ID, PROCEDURE_PROFILES, get_profile
from app.services.media_processor import run_processing_job
from app.services.memory_engine import LocalSQLiteFTSMemoryEngine

router = APIRouter(prefix="/cases/{case_id}", tags=["processing"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _job_to_read(job: ProcessingJob) -> ProcessingJobRead:
    return ProcessingJobRead(
        id=job.id,
        case_id=job.case_id,
        asset_id=job.asset_id,
        status=job.status,
        current_step=job.current_step,
        progress_percent=job.progress_percent,
        mode=job.mode,
        sampling_fps=job.sampling_fps,
        max_frames=job.max_frames,
        frames_extracted=job.frames_extracted,
        window_ms=job.window_ms,
        overlap_ms=job.overlap_ms,
        window_sample_fps=job.window_sample_fps,
        profile_id=job.profile_id,
        profile_version=job.profile_version,
        windows_total=job.windows_total,
        windows_completed=job.windows_completed,
        windows_failed=job.windows_failed,
        coverage_status=job.coverage_status,
        coverage_note=job.coverage_note,
        source_sha256=job.source_sha256,
        prompt_version=job.prompt_version,
        processing_version=job.processing_version,
        has_audio=job.has_audio,
        audio_extracted=job.audio_extracted,
        audio_url=f"/media/{job.audio_relative_path}" if job.audio_relative_path else None,
        audio_duration_seconds=job.audio_duration_seconds,
        transcript_status=job.transcript_status,
        ai_provider=job.ai_provider,
        ai_inference_status=job.ai_inference_status,
        ai_inference_message=job.ai_inference_message,
        error_message=job.error_message,
        attempt_count=job.attempt_count,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
        updated_at=job.updated_at,
    )


def _obs_to_read(obs: MediaObservation) -> MediaObservationRead:
    return MediaObservationRead(
        id=obs.id,
        case_id=obs.case_id,
        asset_id=obs.asset_id,
        job_id=obs.job_id,
        modality=obs.modality,
        source_media_time_ms=obs.source_media_time_ms,
        end_media_time_ms=obs.end_media_time_ms,
        received_at=obs.received_at,
        frame_index=obs.frame_index,
        artifact_url=f"/media/{obs.artifact_relative_path}" if obs.artifact_relative_path else None,
        width=obs.width,
        height=obs.height,
        provider=obs.provider,
        summary=obs.summary,
        metadata_json=obs.metadata_json,
        created_at=obs.created_at,
    )


def _require_case_and_asset(case_id: UUID, asset_id: UUID, session: Session) -> tuple[Case, VideoAsset]:
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"},
        )
    asset = session.get(VideoAsset, asset_id)
    if not asset or asset.case_id != case_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Asset {asset_id} not found in case {case_id}"},
        )
    return case, asset


@router.post(
    "/assets/{asset_id}/process",
    response_model=ProcessingJobRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_processing(
    case_id: UUID,
    asset_id: UUID,
    background_tasks: BackgroundTasks,
    payload: ProcessingRequest | None = None,
    session: Session = Depends(get_session),
):
    """
    Start (or return existing idempotent) multimodal preprocessing job for an uploaded recording.

    - Assets that failed FFprobe media validation are recorded as `unsupported` (never crash or fabricate).
    - Re-submitting with the same `sampling_fps` while a job is queued/running or already completed
      returns the existing job unless `force_reprocess=True` (retry).
    """
    _case, asset = _require_case_and_asset(case_id, asset_id, session)
    settings = get_settings()
    req = payload or ProcessingRequest(
        sampling_fps=settings.default_sampling_fps,
        max_frames=settings.max_processing_frames,
    )
    capped_frames = min(req.max_frames, settings.max_processing_frames)

    # Resolve & validate the explicitly selected procedure profile (never filename-based)
    profile = get_profile(req.profile_id) if req.mode == "temporal" else get_profile(DEFAULT_PROFILE_ID)

    # Check prior jobs for idempotency / attempt tracking
    prior_jobs = session.exec(
        select(ProcessingJob)
        .where(ProcessingJob.case_id == case_id, ProcessingJob.asset_id == asset_id)
        .order_by(ProcessingJob.created_at.desc())
    ).all()

    if not req.force_reprocess and prior_jobs:
        # Review corr. 1: idempotency compares the FULL configuration identity —
        # mode, profile id/version, and window params — not merely sampling_fps.
        # A completed job is reused ONLY when the requested configuration matches;
        # changing profile or mode correctly starts fresh work. A queued/running
        # job (any config) conflicts: return it rather than stacking duplicates.
        latest = prior_jobs[0]
        if latest.status in ("queued", "running"):
            return _job_to_read(latest)
        same_config = (
            latest.mode == req.mode
            and abs(latest.sampling_fps - req.sampling_fps) < 1e-6
            and (latest.profile_id or DEFAULT_PROFILE_ID) == profile.id
            and (latest.profile_version or "") == profile.version
            and latest.window_ms == req.window_seconds * 1000
            and latest.overlap_ms == req.overlap_seconds * 1000
            and abs(latest.window_sample_fps - req.window_sample_fps) < 1e-6
        )
        if latest.status == "completed" and same_config:
            return _job_to_read(latest)

    attempt_count = (prior_jobs[0].attempt_count + 1) if prior_jobs else 1

    # Unsupported / failed-validation asset: persist truthful `unsupported` job immediately
    if asset.status == "failed":
        unsupported_job = ProcessingJob(
            case_id=case_id,
            asset_id=asset_id,
            status="unsupported",
            current_step="unsupported",
            progress_percent=0,
            sampling_fps=req.sampling_fps,
            max_frames=capped_frames,
            has_audio=None,
            transcript_status="not_available",
            ai_provider="gemini",
            ai_inference_status="skipped",
            ai_inference_message="Skipped because source media failed FFprobe validation.",
            error_message=(
                "Recording failed media validation and cannot be processed. "
                f"Reason: {asset.error_message or 'corrupt or unreadable video'}"
            ),
            attempt_count=attempt_count,
            started_at=_now(),
            completed_at=_now(),
        )
        session.add(unsupported_job)
        session.commit()
        session.refresh(unsupported_job)
        return _job_to_read(unsupported_job)

    job = ProcessingJob(
        case_id=case_id,
        asset_id=asset_id,
        status="queued",
        current_step="queued",
        progress_percent=0,
        sampling_fps=req.sampling_fps,
        max_frames=capped_frames,
        ai_provider="gemini",
        ai_inference_status="not_configured" if not settings.gemini_api_key.strip() else "unavailable",
        attempt_count=attempt_count,
        mode=req.mode,
        profile_id=profile.id,
        profile_version=profile.version,
        window_ms=req.window_seconds * 1000,
        overlap_ms=req.overlap_seconds * 1000,
        window_sample_fps=req.window_sample_fps,
    )
    session.add(job)
    session.commit()
    session.refresh(job)

    bind = session.get_bind()
    job_id = job.id
    if req.mode == "temporal":
        background_tasks.add_task(
            run_temporal_pipeline,
            job_id,
            lambda: Session(bind),
        )
    else:
        background_tasks.add_task(
            run_processing_job,
            job_id,
            lambda: Session(bind),
        )

    return _job_to_read(job)


@router.get("/assets/{asset_id}/jobs", response_model=List[ProcessingJobRead])
def list_asset_jobs(
    case_id: UUID,
    asset_id: UUID,
    session: Session = Depends(get_session),
):
    _require_case_and_asset(case_id, asset_id, session)
    jobs = session.exec(
        select(ProcessingJob)
        .where(ProcessingJob.case_id == case_id, ProcessingJob.asset_id == asset_id)
        .order_by(ProcessingJob.created_at.desc())
    ).all()
    return [_job_to_read(j) for j in jobs]


@router.get("/jobs/{job_id}", response_model=ProcessingJobRead)
def get_job(
    case_id: UUID,
    job_id: UUID,
    session: Session = Depends(get_session),
):
    job = session.get(ProcessingJob, job_id)
    if not job or job.case_id != case_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Processing job {job_id} not found in case {case_id}"},
        )
    return _job_to_read(job)


@router.get("/assets/{asset_id}/observations", response_model=List[MediaObservationRead])
def list_asset_observations(
    case_id: UUID,
    asset_id: UUID,
    modality: Optional[str] = Query(default=None),
    job_id: Optional[UUID] = Query(default=None),
    session: Session = Depends(get_session),
):
    """
    List time-aligned observations for one asset, ordered by `source_media_time_ms`.

    If `job_id` is omitted, defaults to the most recent completed job (if any) so
    re-runs do not duplicate frames in the UI.
    """
    _require_case_and_asset(case_id, asset_id, session)

    effective_job_id = job_id
    if effective_job_id is None:
        latest_completed = session.exec(
            select(ProcessingJob)
            .where(
                ProcessingJob.case_id == case_id,
                ProcessingJob.asset_id == asset_id,
                ProcessingJob.status == "completed",
            )
            .order_by(ProcessingJob.created_at.desc())
        ).first()
        if latest_completed is None:
            return []
        effective_job_id = latest_completed.id

    stmt = select(MediaObservation).where(
        MediaObservation.case_id == case_id,
        MediaObservation.asset_id == asset_id,
        MediaObservation.job_id == effective_job_id,
    )
    if modality:
        stmt = stmt.where(MediaObservation.modality == modality)
    stmt = stmt.order_by(MediaObservation.source_media_time_ms.asc(), MediaObservation.frame_index.asc())

    rows = session.exec(stmt).all()
    return [_obs_to_read(r) for r in rows]


@router.get("/observations", response_model=List[MediaObservationRead])
def list_case_observations(
    case_id: UUID,
    modality: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
):
    """List all persisted observations scoped strictly to `case_id`."""
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"},
        )
    stmt = select(MediaObservation).where(MediaObservation.case_id == case_id)
    if modality:
        stmt = stmt.where(MediaObservation.modality == modality)
    stmt = stmt.order_by(MediaObservation.source_media_time_ms.asc())
    return [_obs_to_read(r) for r in session.exec(stmt).all()]


# ---------------------------------------------------------------------------
# Temporal Context endpoints (Issue #8, contract §3)
# ---------------------------------------------------------------------------


def _load_temporal_context(
    case_id: UUID, asset_id: UUID, session: Session
) -> tuple[VideoAsset, Optional[ProcessingJob], list[dict], list[dict]]:
    """Load the latest temporal job's validated observations + reviewer corrections."""
    _case, asset = _require_case_and_asset(case_id, asset_id, session)

    latest_temporal = session.exec(
        select(ProcessingJob)
        .where(
            ProcessingJob.case_id == case_id,
            ProcessingJob.asset_id == asset_id,
            ProcessingJob.mode == "temporal",
            ProcessingJob.status.in_(("completed", "partial")),
        )
        .order_by(ProcessingJob.created_at.desc())
    ).first()

    observations: list[dict] = []
    corrections_rows = session.exec(
        select(ContextCorrection)
        .where(ContextCorrection.case_id == case_id, ContextCorrection.asset_id == asset_id)
        .order_by(ContextCorrection.revision)
    ).all()
    corrections = [
        {
            "revision": c.revision,
            "start_ms": c.start_ms,
            "end_ms": c.end_ms,
            "corrected_activity": c.corrected_activity,
            "reason": c.reason,
            "actor": c.actor,
        }
        for c in corrections_rows
    ]

    if latest_temporal is not None:
        obs_rows = session.exec(
            select(TemporalObservation).where(TemporalObservation.job_id == latest_temporal.id)
        ).all()
        observations = [
            {
                "id": str(o.id),
                "start_ms": o.start_ms,
                "end_ms": o.end_ms,
                "activity_candidate": o.activity_candidate,
                "visibility": o.visibility,
                "description": o.description,
                "uncertainty_note": o.uncertainty_note,
                "provider": o.provider,
                "model": o.model,
                "evidence_kind": o.evidence_kind,
            }
            for o in obs_rows
        ]
    return asset, latest_temporal, observations, corrections


def _state_at_local(states: list[dict], at_ms: int) -> Optional[dict]:
    """
    Review corr. 3: return the state whose interval COVERS at_ms, or None when
    at_ms falls in an unobserved gap — the prior state is never carried
    indefinitely through unobserved time (honest unknown).
    """
    covering = [s for s in states if s["start_ms"] <= at_ms <= s["end_ms"]]
    if not covering:
        return None
    precedence = {"reviewer_correction": 3, "derived": 2, "uncertain": 1}
    return max(covering, key=lambda s: (precedence.get(s["confidence"], 0), s["start_ms"]))


@router.get("/assets/{asset_id}/context", response_model=ContextAtResponse)
def get_context_at(
    case_id: UUID,
    asset_id: UUID,
    at_ms: int = Query(..., ge=0),
    session: Session = Depends(get_session),
):
    """
    Coarse activity state at a historical playhead position (contract §3).

    Derived ONLY from validated observations whose evidence started at or before
    `at_ms` — no future evidence leaks into a historical playhead. Unknown /
    uncertain states are first-class honest results.
    """
    asset, job, observations, corrections = _load_temporal_context(case_id, asset_id, session)
    profile = get_profile(job.profile_id if job else None)

    # Review corr. 3: at_ms is bounded by the actual recording duration.
    duration_ms = int(asset.duration_seconds * 1000) if asset.duration_seconds else None
    if duration_ms is not None and at_ms > duration_ms:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "AT_MS_OUT_OF_RANGE",
                "message": f"at_ms {at_ms} exceeds recording duration {duration_ms}ms.",
            },
        )

    states = derive_context_states(
        observations=observations,
        corrections=corrections,
        profile_id=profile.id,
        profile_version=profile.version,
        min_supporting=profile.min_supporting,
        at_ms=at_ms,
        derivation_mode="causal",
        source_sha256=asset.source_sha256,
    )
    state = _state_at_local(states, at_ms)

    if state is None:
        return ContextAtResponse(
            case_id=case_id,
            asset_id=asset_id,
            at_ms=at_ms,
            activity="unknown",
            reason=(
                "No validated temporal observation covers or precedes this playhead position."
                if job
                else "This recording has no completed temporal analysis yet."
            ),
            confidence="unknown",
            profile_id=profile.id,
            profile_version=profile.version,
            derived_from="historical_observations_only",
        )

    obs_read: Optional[ContextObservationRead] = None
    evidence_kinds: list[str] = []
    if state["supporting_observation_ids"]:
        # PR #30 P0: provenance of EVERY supporting observation, not just the first.
        supporting = [
            session.get(TemporalObservation, UUID(x)) for x in state["supporting_observation_ids"]
        ]
        supporting = [o for o in supporting if o is not None]
        evidence_kinds = [o.evidence_kind or "qa_fixture" for o in supporting]
        if supporting:
            o = supporting[0]
            obs_read = ContextObservationRead(
                id=o.id,
                start_ms=o.start_ms,
                end_ms=o.end_ms,
                description=o.description,
                visibility=o.visibility,
                activity_candidate=o.activity_candidate,
                uncertainty_note=o.uncertainty_note,
                provider=o.provider,
                model=o.model,
                evidence_kind=o.evidence_kind,
            )

    from app.evidence import EVIDENCE_QA_FIXTURE

    return ContextAtResponse(
        case_id=case_id,
        asset_id=asset_id,
        at_ms=at_ms,
        activity=state["activity"],
        interval_start_ms=state["start_ms"],
        interval_end_ms=state["end_ms"],
        supporting_observation_ids=[UUID(x) for x in state["supporting_observation_ids"]],
        supporting_count=state["supporting_count"],
        reason=state["reason"],
        confidence=state["confidence"],
        profile_id=profile.id,
        profile_version=profile.version,
        derived_from="historical_observations_only",
        observation=obs_read,
        evidence_kinds=evidence_kinds,
        qa_fixture_support=bool(evidence_kinds) and all(k == EVIDENCE_QA_FIXTURE for k in evidence_kinds),
    )


@router.get("/assets/{asset_id}/context/timeline", response_model=ContextTimelineResponse)
def get_context_timeline(
    case_id: UUID,
    asset_id: UUID,
    session: Session = Depends(get_session),
):
    """Full derived activity timeline + window/coverage accounting (partial coverage explicit)."""
    asset, job, observations, corrections = _load_temporal_context(case_id, asset_id, session)
    profile = get_profile(job.profile_id if job else None)

    states = derive_context_states(
        observations=observations,
        corrections=corrections,
        profile_id=profile.id,
        profile_version=profile.version,
        min_supporting=profile.min_supporting,
    )

    windows: list[ContextWindowRead] = []
    if job is not None:
        win_rows = session.exec(
            select(TemporalWindowRecord)
            .where(TemporalWindowRecord.job_id == job.id)
            .order_by(TemporalWindowRecord.ordinal)
        ).all()
        windows = [
            ContextWindowRead(
                id=w.id,
                ordinal=w.ordinal,
                start_ms=w.start_ms,
                end_ms=w.end_ms,
                status=w.status,
                provider=w.provider,
                model=w.model,
                validation_notes=w.validation_notes,
                error_message=w.error_message,
            )
            for w in win_rows
        ]

    obs_reads = sorted(
        [
            ContextObservationRead(
                id=UUID(o["id"]),
                start_ms=o["start_ms"],
                end_ms=o["end_ms"],
                description=o["description"],
                visibility=o["visibility"],
                activity_candidate=o["activity_candidate"],
                uncertainty_note=o.get("uncertainty_note"),
                provider=o["provider"],
                model=o.get("model"),
                evidence_kind=o.get("evidence_kind"),
            )
            for o in observations
        ],
        key=lambda x: x.start_ms,
    )

    return ContextTimelineResponse(
        case_id=case_id,
        asset_id=asset_id,
        profile_id=profile.id,
        profile_version=profile.version,
        mode="temporal",
        job_id=job.id if job else None,
        job_status=job.status if job else None,
        coverage_status=job.coverage_status if job else "pending",
        coverage_note=job.coverage_note if job else None,
        coverage_start_ms=0,
        coverage_end_ms=int(asset.duration_seconds * 1000) if asset.duration_seconds else 0,
        windows_total=job.windows_total if job else 0,
        windows_completed=job.windows_completed if job else 0,
        windows_failed=job.windows_failed if job else 0,
        duration_ms=int(asset.duration_seconds * 1000) if asset.duration_seconds else None,
        states=[
            ContextStateRead(
                activity=s["activity"],
                start_ms=s["start_ms"],
                end_ms=s["end_ms"],
                supporting_observation_ids=[UUID(x) for x in s["supporting_observation_ids"]],
                supporting_count=s["supporting_count"],
                reason=s["reason"],
                confidence=s["confidence"],
                profile_id=s.get("profile_id", profile.id),
                profile_version=s.get("profile_version", profile.version),
            )
            for s in states
        ],
        observations=obs_reads,
        windows=windows,
    )


@router.post("/assets/{asset_id}/context/corrections", response_model=ContextCorrectionRead, status_code=201)
def add_context_correction(
    case_id: UUID,
    asset_id: UUID,
    payload: ContextCorrectionRequest,
    session: Session = Depends(get_session),
):
    """
    Append-only reviewer correction with optimistic concurrency (contract §3).

    - `expected_revision` must equal the asset's current correction revision
      (409 CONFLICT otherwise) so stale concurrent edits are rejected.
    - `corrected_activity` must belong to the selected procedure profile's
      allowed coarse activities.
    - Corrections are never updated or deleted after creation.
    """
    _case, asset = _require_case_and_asset(case_id, asset_id, session)

    latest_temporal = session.exec(
        select(ProcessingJob)
        .where(
            ProcessingJob.case_id == case_id,
            ProcessingJob.asset_id == asset_id,
            ProcessingJob.mode == "temporal",
        )
        .order_by(ProcessingJob.created_at.desc())
    ).first()
    profile = get_profile(latest_temporal.profile_id if latest_temporal else None)

    if payload.corrected_activity not in profile.allowed_activities:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "ACTIVITY_NOT_ALLOWED",
                "message": (
                    f"'{payload.corrected_activity}' is not an allowed activity for profile "
                    f"'{profile.id}' (allowed: {', '.join(profile.allowed_activities)})."
                ),
            },
        )
    if payload.end_ms <= payload.start_ms:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_INTERVAL", "message": "end_ms must be greater than start_ms."},
        )

    current_revision = len(
        session.exec(
            select(ContextCorrection).where(
                ContextCorrection.case_id == case_id,
                ContextCorrection.asset_id == asset_id,
            )
        ).all()
    )
    if payload.expected_revision != current_revision:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "STALE_REVISION",
                "message": (
                    f"Expected revision {payload.expected_revision} does not match current "
                    f"revision {current_revision}; reload the timeline and retry."
                ),
            },
        )

    duration_ms = int(asset.duration_seconds * 1000) if asset.duration_seconds else None
    if duration_ms is not None and payload.end_ms > duration_ms:
        raise HTTPException(
            status_code=422,
            detail={"code": "INVALID_INTERVAL", "message": f"end_ms exceeds recording duration ({duration_ms}ms)."},
        )

    correction = ContextCorrection(
        case_id=case_id,
        asset_id=asset_id,
        revision=current_revision + 1,
        start_ms=payload.start_ms,
        end_ms=payload.end_ms,
        corrected_activity=payload.corrected_activity,
        reason=payload.reason,
        actor=payload.actor,
        # Corrections are scoped to the recording content + profile version so
        # they never silently apply to a replaced source or changed profile.
        source_sha256=asset.source_sha256,
        profile_id=profile.id,
        profile_version=profile.version,
    )
    session.add(correction)
    session.commit()
    session.refresh(correction)

    # Rebuild derived state so the correction takes effect immediately
    if latest_temporal is not None:
        from app.services.context_pipeline import _build_state_snapshots, _sync_media_observations

        _build_state_snapshots(session, latest_temporal, profile)
        _sync_media_observations(session, latest_temporal, profile)
        LocalSQLiteFTSMemoryEngine(session).index(case_id, asset_id)

    return correction


@router.get("/assets/{asset_id}/context/corrections", response_model=List[ContextCorrectionRead])
def list_context_corrections(
    case_id: UUID,
    asset_id: UUID,
    session: Session = Depends(get_session),
):
    _require_case_and_asset(case_id, asset_id, session)
    rows = session.exec(
        select(ContextCorrection)
        .where(ContextCorrection.case_id == case_id, ContextCorrection.asset_id == asset_id)
        .order_by(ContextCorrection.revision)
    ).all()
    return rows


@router.post("/assets/{asset_id}/context/retry-failed", response_model=ProcessingJobRead)
def retry_failed_temporal_windows(
    case_id: UUID,
    asset_id: UUID,
    background_tasks: BackgroundTasks,
    session: Session = Depends(get_session),
):
    """Retry ONLY failed temporal windows (contract §3); completed windows are never re-sent."""
    _case, asset = _require_case_and_asset(case_id, asset_id, session)
    latest_temporal = session.exec(
        select(ProcessingJob)
        .where(
            ProcessingJob.case_id == case_id,
            ProcessingJob.asset_id == asset_id,
            ProcessingJob.mode == "temporal",
        )
        .order_by(ProcessingJob.created_at.desc())
    ).first()
    if latest_temporal is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "No temporal processing job exists for this asset."},
        )

    bind = session.get_bind()
    job_id = latest_temporal.id
    background_tasks.add_task(
        retry_failed_windows,
        job_id,
        lambda: Session(bind),
    )
    return _job_to_read(latest_temporal)
