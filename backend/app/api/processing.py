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
from app.models import Case, MediaObservation, ProcessingJob, VideoAsset
from app.schemas import MediaObservationRead, ProcessingJobRead, ProcessingRequest
from app.services.media_processor import run_processing_job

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
        sampling_fps=job.sampling_fps,
        max_frames=job.max_frames,
        frames_extracted=job.frames_extracted,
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

    # Check prior jobs for idempotency / attempt tracking
    prior_jobs = session.exec(
        select(ProcessingJob)
        .where(ProcessingJob.case_id == case_id, ProcessingJob.asset_id == asset_id)
        .order_by(ProcessingJob.created_at.desc())
    ).all()

    if not req.force_reprocess and prior_jobs:
        latest = prior_jobs[0]
        if latest.status in ("queued", "running"):
            return _job_to_read(latest)
        if latest.status == "completed" and abs(latest.sampling_fps - req.sampling_fps) < 1e-6:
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
    )
    session.add(job)
    session.commit()
    session.refresh(job)

    bind = session.get_bind()
    job_id = job.id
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
