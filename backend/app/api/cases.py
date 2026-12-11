from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlmodel import Session, select

from app.db import get_session
from app.models import Case, MediaObservation, ProcessingJob, VideoAsset
from app.schemas import CaseCreate, CaseRead, CaseUpdate
from app.services.memory_engine import INDEXABLE_MODALITIES

router = APIRouter(prefix="/cases", tags=["cases"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _case_to_read(case: Case, session: Session) -> CaseRead:
    """Build CaseRead enriched with real SQLite-derived recording counts, duration, poster & status."""
    assets = session.exec(
        select(VideoAsset)
        .where(VideoAsset.case_id == case.id)
        .order_by(VideoAsset.created_at.desc())
    ).all()

    asset_count = len(assets)
    durations = [a.duration_seconds for a in assets if a.duration_seconds is not None]
    total_duration = round(sum(durations), 2) if durations else None

    if asset_count == 0:
        media_status = "empty"
    elif any(a.status == "ready" for a in assets):
        media_status = "validated"
    else:
        media_status = "failed"

    # Latest extracted poster frame from any asset in this case (prefer newest asset's first keyframe)
    poster_url: str | None = None
    for asset in assets:
        frame_obs = session.exec(
            select(MediaObservation)
            .where(
                MediaObservation.case_id == case.id,
                MediaObservation.asset_id == asset.id,
                MediaObservation.modality.in_(("video_frame", "scene_event")),  # type: ignore[attr-defined]
                MediaObservation.artifact_relative_path.is_not(None),  # type: ignore[union-attr]
            )
            .order_by(MediaObservation.source_media_time_ms.asc())
        ).first()
        if frame_obs and frame_obs.artifact_relative_path:
            poster_url = f"/media/{frame_obs.artifact_relative_path}"
            break

    # Derive honest analysis_status across case processing jobs
    jobs = session.exec(
        select(ProcessingJob)
        .where(ProcessingJob.case_id == case.id)
        .order_by(ProcessingJob.created_at.desc())
    ).all()
    if any(j.status in ("queued", "running") for j in jobs):
        analysis_status = "processing"
    elif any(j.status == "completed" and j.ai_inference_status == "completed" for j in jobs):
        analysis_status = "indexed"
    elif any(j.status == "completed" for j in jobs):
        analysis_status = "preprocessed_no_ai"
    else:
        analysis_status = "not_indexed"

    # Count genuine indexed-modality observations from latest completed job per asset
    indexed_event_count = 0
    for asset in assets:
        latest_done = next(
            (j for j in jobs if j.asset_id == asset.id and j.status == "completed"),
            None,
        )
        if latest_done is None:
            continue
        obs_rows = session.exec(
            select(MediaObservation).where(
                MediaObservation.case_id == case.id,
                MediaObservation.asset_id == asset.id,
                MediaObservation.job_id == latest_done.id,
                MediaObservation.modality.in_(INDEXABLE_MODALITIES),  # type: ignore[attr-defined]
            )
        ).all()
        indexed_event_count += len(obs_rows)

    return CaseRead(
        id=case.id,
        title=case.title,
        procedure_type=case.procedure_type,
        description=case.description,
        asset_count=asset_count,
        total_duration_seconds=total_duration,
        poster_url=poster_url,
        media_status=media_status,
        analysis_status=analysis_status,
        indexed_event_count=indexed_event_count,
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


@router.post("", response_model=CaseRead, status_code=status.HTTP_201_CREATED)
def create_case(payload: CaseCreate, session: Session = Depends(get_session)):
    case = Case(
        title=payload.title,
        procedure_type=payload.procedure_type,
        description=payload.description,
    )
    session.add(case)
    session.commit()
    session.refresh(case)
    return _case_to_read(case, session)


@router.get("", response_model=List[CaseRead])
def list_cases(
    classification: Optional[str] = Query(default=None, pattern="^(standard|example|development_fixture)$"),
    session: Session = Depends(get_session),
):
    """List cases ordered newest-first. Optional `classification` filter for
    library surfaces (standard | example | development_fixture); omitted
    returns everything. Null case_class reads as standard."""
    cases = session.exec(select(Case).order_by(Case.created_at.desc())).all()
    if classification is not None:
        if classification == "standard":
            cases = [c for c in cases if (c.case_class or "standard") == "standard"]
        else:
            cases = [c for c in cases if c.case_class == classification]
    return [_case_to_read(c, session) for c in cases]


@router.get("/{case_id}", response_model=CaseRead)
def get_case(case_id: UUID, session: Session = Depends(get_session)):
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    return _case_to_read(case, session)


@router.patch("/{case_id}", response_model=CaseRead)
def update_case(case_id: UUID, payload: CaseUpdate, session: Session = Depends(get_session)):
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(case, key, value)
    case.updated_at = _now()
    session.add(case)
    session.commit()
    session.refresh(case)
    return _case_to_read(case, session)


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_case(case_id: UUID, session: Session = Depends(get_session)):
    """Remove a case row.

    KNOWN LIMITATION (documented, not hidden): this endpoint deletes ONLY the
    case row. Dependent records (video assets, observations, jobs, captures,
    checkpoints, decisions, reports) and files under the media root are NOT
    cleaned up — they are orphaned. Because safe deletion is not yet
    implemented, the product UI deliberately does NOT expose this endpoint;
    it remains available for explicit administrative/API use and for the
    regression test that pins the current behavior until safe deletion ships.
    """
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    session.delete(case)
    session.commit()
