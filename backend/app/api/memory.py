from __future__ import annotations

"""
Case-scoped Memory Engine API endpoints (Issue #7 / SUT-06).

Endpoints (all strictly scoped to `case_id`):
  - GET  /api/cases/{case_id}/memory/status   -> active provider, modalities & counts
  - POST /api/cases/{case_id}/memory/index    -> (re)index processed observations idempotently
  - POST /api/cases/{case_id}/memory/search   -> search case evidence & return seekable citations
  - GET  /api/cases/{case_id}/memory/excerpt  -> fetch exact source span excerpt
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlmodel import Session

from app.db import get_session
from app.models import Case, VideoAsset
from app.schemas import (
    MemoryCitationRead,
    MemoryIndexRequest,
    MemoryIndexStatusRead,
    MemorySearchRequest,
    MemorySearchResponse,
)
from app.services.memory_engine import MemoryCitation, MemoryIndexStatus, get_memory_engine

router = APIRouter(prefix="/cases/{case_id}/memory", tags=["memory"])


def _require_case(case_id: UUID, session: Session) -> Case:
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"},
        )
    return case


def _status_to_read(st: MemoryIndexStatus) -> MemoryIndexStatusRead:
    return MemoryIndexStatusRead(
        case_id=st.case_id,
        state=st.state,
        provider=st.provider,
        enabled_modalities=st.enabled_modalities,
        indexed_asset_ids=st.indexed_asset_ids,
        indexed_document_count=st.indexed_document_count,
        ai_observations_count=st.ai_observations_count,
        qa_fixture_count=st.qa_fixture_count,
        unverified_count=st.unverified_count,
        deterministic_events_count=st.deterministic_events_count,
        videodb_configured=st.videodb_configured,
        gemini_configured=st.gemini_configured,
        message=st.message,
    )


def _citation_to_read(c: MemoryCitation) -> MemoryCitationRead:
    return MemoryCitationRead(
        case_id=c.case_id,
        source_asset_id=c.source_asset_id,
        start_ms=c.start_ms,
        end_ms=c.end_ms,
        excerpt_text=c.excerpt_text,
        modality=c.modality,
        extraction_source=c.extraction_source,
        provider=c.provider,
        model_metadata=c.model_metadata,
        model_generated=c.model_generated,
        evidence_kind=c.evidence_kind,
        uncertainty_note=c.uncertainty_note,
        artifact_url=c.artifact_url,
        recording_filename=c.recording_filename,
        relevance_score=c.relevance_score,
        relevance_is_not_truth=c.relevance_is_not_truth,
    )


@router.get("/status", response_model=MemoryIndexStatusRead)
def get_memory_status(
    case_id: UUID,
    provider: Optional[str] = Query(default=None, pattern="^(local|videodb)$"),
    session: Session = Depends(get_session),
):
    _require_case(case_id, session)
    engine = get_memory_engine(session, preferred_provider=provider)
    return _status_to_read(engine.status(case_id))


@router.post("/index", response_model=MemoryIndexStatusRead)
def index_case_memory(
    case_id: UUID,
    payload: MemoryIndexRequest | None = None,
    session: Session = Depends(get_session),
):
    _require_case(case_id, session)
    req = payload or MemoryIndexRequest()
    if req.asset_id is not None:
        asset = session.get(VideoAsset, req.asset_id)
        if not asset or asset.case_id != case_id:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": f"Asset {req.asset_id} not found in case {case_id}"},
            )
    engine = get_memory_engine(session, preferred_provider=req.provider)
    return _status_to_read(engine.index(case_id, req.asset_id))


@router.post("/search", response_model=MemorySearchResponse)
def search_case_memory(
    case_id: UUID,
    payload: MemorySearchRequest,
    session: Session = Depends(get_session),
):
    _require_case(case_id, session)
    engine = get_memory_engine(session, preferred_provider=payload.provider)
    res = engine.search(
        case_id=case_id,
        query=payload.query,
        mode=payload.mode,  # type: ignore[arg-type]
        limit=payload.limit,
    )
    return MemorySearchResponse(
        case_id=res.case_id,
        query=res.query,
        mode=res.mode,
        status=res.status,
        provider=res.provider,
        hits=[_citation_to_read(h) for h in res.hits],
        message=res.message,
    )


@router.get("/excerpt", response_model=MemoryCitationRead)
def get_memory_excerpt(
    case_id: UUID,
    asset_id: UUID = Query(...),
    start_ms: int = Query(..., ge=0),
    end_ms: int = Query(..., ge=0),
    session: Session = Depends(get_session),
):
    _require_case(case_id, session)
    asset = session.get(VideoAsset, asset_id)
    if not asset or asset.case_id != case_id:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": f"Asset {asset_id} not found in case {case_id}"},
        )
    engine = get_memory_engine(session)
    citation = engine.get_excerpt(case_id, asset_id, start_ms, end_ms)
    if citation is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "No observation found in the requested source time span."},
        )
    return _citation_to_read(citation)
