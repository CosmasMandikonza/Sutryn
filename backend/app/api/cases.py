from __future__ import annotations

from datetime import datetime, timezone
from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.db import get_session
from app.models import Case
from app.schemas import CaseCreate, CaseRead, CaseUpdate

router = APIRouter(prefix="/cases", tags=["cases"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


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
    return case


@router.get("", response_model=List[CaseRead])
def list_cases(session: Session = Depends(get_session)):
    return session.exec(select(Case).order_by(Case.created_at.desc())).all()


@router.get("/{case_id}", response_model=CaseRead)
def get_case(case_id: UUID, session: Session = Depends(get_session)):
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    return case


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
    return case


@router.delete("/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_case(case_id: UUID, session: Session = Depends(get_session)):
    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    session.delete(case)
    session.commit()
