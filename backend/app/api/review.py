from __future__ import annotations

"""
Sentinel review / briefing / capture / report API (Issues #10 & #12, contract §6).

Routes adapted to the existing `/cases/{case_id}` prefix convention.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.config import get_settings
from app.db import get_session
from app.models import Case, ProcessingJob, TemporalObservation, VideoAsset
from app.models_review import (
    CheckpointDefinition,
    CheckpointInstance,
    ReviewDecision,
    SessionReportRevision,
    SourceCapture,
)
from app.evidence import EVIDENCE_LIVE_MODEL, EVIDENCE_QA_FIXTURE, classify_provider
from app.services.procedure_profiles import get_profile
from app.services.context_pipeline import derive_context_states
from app.services.storage import get_absolute_path, _media_root

router = APIRouter(prefix="/cases/{case_id}", tags=["review"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require_case(case_id: UUID, session: Session) -> None:
    if not session.get(Case, case_id):
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})


# ---------------------------------------------------------------------------
# Simulation Briefing
# ---------------------------------------------------------------------------


class BriefingUpdate(BaseModel):
    simulation_objectives: Optional[str] = Field(default=None, max_length=2000)
    equipment_notes: Optional[str] = Field(default=None, max_length=2000)


def _read_briefing_meta(case) -> dict:
    """Structured briefing fields. Primary storage is case.briefing_json;
    legacy cases that stored briefing keys inside the description JSON are
    read as a fallback (never written back)."""
    if case.briefing_json:
        try:
            meta = json.loads(case.briefing_json)
            if isinstance(meta, dict):
                return meta
        except json.JSONDecodeError:
            pass
    if case.description:
        try:
            meta = json.loads(case.description)
            if isinstance(meta, dict):
                return meta
        except json.JSONDecodeError:
            pass
    return {}


@router.get("/briefing")
def get_briefing(case_id: UUID, session: Session = Depends(get_session)):
    """Structured briefing from actual entered case info — editable, persisted."""
    from app.models import Case

    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    briefing_meta = _read_briefing_meta(case)
    return {
        "case_id": str(case.id),
        "title": case.title or "Not provided",
        "procedure_type": case.procedure_type or "Not provided",
        # The user's own case description prose — returned VERBATIM, never
        # replaced by briefing JSON.
        "description": case.description or "Not provided",
        "simulation_objectives": briefing_meta.get("simulation_objectives", "Not provided"),
        "equipment_notes": briefing_meta.get("equipment_notes", "Not provided"),
        "status": "simulation_only",
    }


@router.put("/briefing")
def update_briefing(case_id: UUID, payload: BriefingUpdate, session: Session = Depends(get_session)):
    """Persist briefing fields into the DEDICATED briefing_json column.

    PR #30 review (binding): the user's free-text case description must be
    preserved byte-for-byte — briefing fields never touch case.description.
    """
    from app.models import Case

    case = session.get(Case, case_id)
    if not case:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Case {case_id} not found"})
    try:
        existing = json.loads(case.briefing_json) if case.briefing_json else {}
        if not isinstance(existing, dict):
            existing = {}
    except (json.JSONDecodeError, TypeError):
        existing = {}
    if payload.simulation_objectives is not None:
        existing["simulation_objectives"] = payload.simulation_objectives
    if payload.equipment_notes is not None:
        existing["equipment_notes"] = payload.equipment_notes
    case.briefing_json = json.dumps(existing)
    case.updated_at = _now()
    session.add(case)
    session.commit()
    return get_briefing(case_id, session)


# ---------------------------------------------------------------------------
# Checkpoints
# ---------------------------------------------------------------------------


@router.get("/checkpoints", response_model=List[dict])
def list_checkpoints(case_id: UUID, session: Session = Depends(get_session)):
    """Full review context per checkpoint: the educator review QUESTION, the
    actual supporting evidence with provenance, the server revision, and the
    append-only decision history. Cross-recording navigation uses asset_id +
    start_ms."""
    _require_case(case_id, session)
    rows = session.exec(
        select(CheckpointInstance).where(CheckpointInstance.case_id == case_id)
    ).all()
    definitions = {d.id: d for d in session.exec(select(CheckpointDefinition)).all()}
    decisions = session.exec(
        select(ReviewDecision).where(ReviewDecision.case_id == case_id).order_by(ReviewDecision.revision)
    ).all()
    decisions_by_cp: dict[str, list[ReviewDecision]] = {}
    for d in decisions:
        decisions_by_cp.setdefault(str(d.checkpoint_id), []).append(d)

    out = []
    for cp in rows:
        definition = definitions.get(cp.definition_id)
        evidence_rows = []
        for eid in json.loads(cp.evidence_ids):
            try:
                o = session.get(TemporalObservation, UUID(eid))
            except ValueError:
                o = None
            if o:
                evidence_rows.append({
                    "id": str(o.id),
                    "start_ms": o.start_ms,
                    "end_ms": o.end_ms,
                    "description": o.description,
                    "evidence_kind": o.evidence_kind or classify_provider(o.provider),
                    "provider": o.provider,
                })
        out.append({
            "id": str(cp.id),
            "asset_id": str(cp.asset_id),
            "definition_id": str(cp.definition_id),
            "status": cp.status,
            "start_ms": cp.start_ms,
            "end_ms": cp.end_ms,
            "evidence_ids": json.loads(cp.evidence_ids),
            "review_question": definition.review_question if definition else "Educator review requested.",
            "state_revision": cp.state_revision,
            "evidence": evidence_rows,
            "decisions": [
                {
                    "revision": d.revision,
                    "decision": d.decision,
                    "note": d.note,
                    "actor": d.actor,
                    "created_at": d.created_at.isoformat(),
                }
                for d in decisions_by_cp.get(str(cp.id), [])
            ],
            "source_sha256": cp.source_sha256,
            "created_at": cp.created_at.isoformat(),
        })
    return out


class ManualCheckpointRequest(BaseModel):
    asset_id: str
    start_ms: int = Field(ge=0)
    end_ms: Optional[int] = Field(default=None, ge=0)
    review_question: str = Field(min_length=3, max_length=300)
    actor: str = Field(default="local_educator", max_length=64)


@router.post("/checkpoints/manual", response_model=dict, status_code=201)
def create_manual_checkpoint(
    case_id: UUID,
    payload: ManualCheckpointRequest,
    session: Session = Depends(get_session),
):
    """Educator-defined MANUAL review checkpoint at a chosen span. Carries no
    auto-generated evidence (honest by construction) and never collides with
    analysis-generated candidates (its definition profile is manual-only)."""
    _require_case(case_id, session)
    aid = UUID(payload.asset_id)
    asset = session.get(VideoAsset, aid)
    if not asset or asset.case_id != case_id:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "Asset not found"})
    duration_ms = int(asset.duration_seconds * 1000) if asset.duration_seconds else 0
    start_ms = payload.start_ms
    end_ms = payload.end_ms if payload.end_ms is not None else min(start_ms + 5000, duration_ms)
    if end_ms > duration_ms:
        end_ms = duration_ms
    if start_ms >= end_ms:
        raise HTTPException(422, detail={"code": "INVALID_SPAN", "message": "start_ms must be before end_ms within the recording."})

    definition = CheckpointDefinition(
        profile_id="manual_educator",
        profile_version="1.0.0",
        trigger_activity="manual_review",
        review_question=payload.review_question,
        required_evidence_count=0,
    )
    session.add(definition)
    session.commit()
    session.refresh(definition)

    cp = CheckpointInstance(
        case_id=case_id,
        asset_id=aid,
        definition_id=definition.id,
        evidence_ids=json.dumps([]),
        start_ms=start_ms,
        end_ms=end_ms,
        source_sha256=asset.source_sha256,
    )
    session.add(cp)
    session.commit()
    session.refresh(cp)
    return {
        "id": str(cp.id),
        "asset_id": str(cp.asset_id),
        "status": cp.status,
        "start_ms": cp.start_ms,
        "end_ms": cp.end_ms,
        "review_question": payload.review_question,
    }


@router.post("/checkpoints/generate", response_model=List[dict])
def generate_checkpoints(case_id: UUID, session: Session = Depends(get_session)):
    """
    Generate checkpoint candidates from validated temporal observations matched
    to educator-defined checkpoint definitions. Only fires when actual validated
    supporting evidence exists — never from absence of evidence.
    """
    _require_case(case_id, session)

    # Load educator-defined checkpoint definitions
    definitions = session.exec(select(CheckpointDefinition)).all()
    if not definitions:
        # Seed a default non-clinical checkpoint definition for peg_transfer
        seed = CheckpointDefinition(
            profile_id="peg_transfer",
            profile_version="1.0.0",
            trigger_activity="object_transport",
            review_question="Review this object transfer — was it visible and controlled?",
            required_evidence_count=1,
        )
        session.add(seed)
        session.commit()
        session.refresh(seed)
        definitions = [seed]

    generated = []
    for asset in session.exec(select(VideoAsset).where(VideoAsset.case_id == case_id)).all():
        latest_temporal = session.exec(
            select(ProcessingJob)
            .where(
                ProcessingJob.case_id == case_id,
                ProcessingJob.asset_id == asset.id,
                ProcessingJob.mode == "temporal",
                ProcessingJob.status.in_(("completed", "partial")),
            )
            .order_by(ProcessingJob.created_at.desc())
        ).first()
        if latest_temporal is None:
            continue

        obs_rows = session.exec(
            select(TemporalObservation).where(TemporalObservation.job_id == latest_temporal.id)
        ).all()
        # PR #30 P0: QA-fixture / deterministic rows can NEVER evidence a
        # checkpoint — only provably live-model observations qualify.
        obs_rows = [o for o in obs_rows if o.evidence_kind == EVIDENCE_LIVE_MODEL]

        # Review corr. 3 fix: use the CORRECTED context reducer (with visibility
        # filter, dedup, min-support) rather than raw activity_candidate matching.
        profile = get_profile(latest_temporal.profile_id)
        observations = [
            {
                "id": str(o.id),
                "start_ms": o.start_ms,
                "end_ms": o.end_ms,
                "activity_candidate": o.activity_candidate,
                "visibility": o.visibility,
                "window_id": str(o.window_id),
            }
            for o in obs_rows
        ]
        states = derive_context_states(
            observations=observations,
            corrections=[],
            profile_id=profile.id,
            profile_version=profile.version,
            min_supporting=profile.min_supporting,
            source_sha256=asset.source_sha256,
        )

        for d in definitions:
            if d.profile_id != latest_temporal.profile_id:
                continue
            # Only use DERIVED states (not uncertain, not reviewer-corrected)
            supporting_states = [
                s for s in states
                if s["activity"] == d.trigger_activity
                and s["confidence"] == "derived"
                and s["supporting_count"] >= d.required_evidence_count
            ]
            if not supporting_states:
                continue

            for s in supporting_states:
                evidence_ids = json.dumps(s["supporting_observation_ids"])
                # Source/version-aware unique key (review corr. 3 fix)
                unique_key = f"{d.id}:{asset.source_sha256}:{s['start_ms']}"

                existing = session.exec(
                    select(CheckpointInstance).where(
                        CheckpointInstance.case_id == case_id,
                        CheckpointInstance.asset_id == asset.id,
                        CheckpointInstance.definition_id == d.id,
                        CheckpointInstance.start_ms == s["start_ms"],
                        CheckpointInstance.source_sha256 == asset.source_sha256,
                    )
                ).first()
                if existing:
                    continue  # idempotent

                cp = CheckpointInstance(
                    case_id=case_id,
                    asset_id=asset.id,
                    definition_id=d.id,
                    evidence_ids=evidence_ids,
                    start_ms=s["start_ms"],
                    end_ms=s["end_ms"],
                    source_sha256=asset.source_sha256,
                )
                session.add(cp)
                session.commit()
                session.refresh(cp)
                generated.append({"id": str(cp.id), "status": cp.status, "start_ms": cp.start_ms})

    return generated


class ReviewDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(confirmed|dismissed|unresolved)$")
    note: Optional[str] = Field(default=None, max_length=500)
    actor: str = Field(default="local_reviewer", max_length=64)
    expected_revision: int = Field(ge=0)


@router.post("/checkpoints/{checkpoint_id}/decisions", response_model=dict, status_code=201)
def add_review_decision(
    case_id: UUID,
    checkpoint_id: UUID,
    payload: ReviewDecisionRequest,
    session: Session = Depends(get_session),
):
    """Append-only review decision with optimistic concurrency."""
    cp = session.get(CheckpointInstance, checkpoint_id)
    if not cp or cp.case_id != case_id:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "Checkpoint not found"})

    current_revision = len(
        session.exec(
            select(ReviewDecision).where(ReviewDecision.checkpoint_id == checkpoint_id)
        ).all()
    )
    if payload.expected_revision != current_revision:
        raise HTTPException(409, detail={"code": "STALE_REVISION", "message": f"Expected {payload.expected_revision}, current {current_revision}"})

    decision = ReviewDecision(
        checkpoint_id=checkpoint_id,
        case_id=case_id,
        revision=current_revision + 1,
        decision=payload.decision,
        note=payload.note,
        actor=payload.actor,
    )
    session.add(decision)
    cp.status = payload.decision
    cp.state_revision = current_revision + 1
    cp.updated_at = _now()
    session.add(cp)
    session.commit()
    session.refresh(decision)
    return {
        "id": str(decision.id),
        "checkpoint_id": str(checkpoint_id),
        "revision": decision.revision,
        "decision": decision.decision,
        "note": decision.note,
        "actor": decision.actor,
    }


# ---------------------------------------------------------------------------
# Source Captures
# ---------------------------------------------------------------------------


class CaptureRequest(BaseModel):
    asset_id: str
    at_ms: int = Field(ge=0)
    note: Optional[str] = Field(default=None, max_length=500)
    actor: str = Field(default="local_reviewer", max_length=64)


@router.post("/captures", response_model=dict, status_code=201)
def create_source_capture(
    case_id: UUID,
    payload: CaptureRequest,
    session: Session = Depends(get_session),
):
    """Server-generated durable source-frame capture with verified storage."""
    from app.services.media_processor import _extract_single_frame, _ffmpeg_path
    from app.services.temporal import compute_source_sha256
    import shutil

    aid = UUID(payload.asset_id)
    asset = session.get(VideoAsset, aid)
    if not asset or asset.case_id != case_id:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": "Asset not found"})
    if asset.status != "ready":
        raise HTTPException(422, detail={"code": "ASSET_NOT_PLAYABLE", "message": "Recording failed validation"})

    source_path = get_absolute_path(asset.relative_path)
    duration_ms = int(asset.duration_seconds * 1000) if asset.duration_seconds else 0
    if payload.at_ms > duration_ms:
        raise HTTPException(422, detail={"code": "AT_MS_OUT_OF_RANGE", "message": f"at_ms exceeds recording duration ({duration_ms}ms)"})

    try:
        ffmpeg = _ffmpeg_path()
    except RuntimeError as e:
        raise HTTPException(503, detail={"code": "FFMPEG_UNAVAILABLE", "message": str(e)})

    # Server-side extraction (verified against source duration)
    capture_dir = _media_root() / "captures" / str(case_id) / str(aid)
    capture_dir.mkdir(parents=True, exist_ok=True)
    # PR #30 review: captures are immutable artifacts — the file name carries a
    # unique capture id so two captures at the same timestamp never overwrite
    # each other, and the source hash is computed FRESH at capture time rather
    # than reusing the cached upload hash (proves the exact bytes captured).
    capture_uid = uuid4().hex[:12]
    img_name = f"capture_{capture_uid}_{payload.at_ms}ms.jpg"
    img_path = capture_dir / img_name
    ok = _extract_single_frame(ffmpeg, source_path, payload.at_ms, img_path)
    if not ok:
        raise HTTPException(500, detail={"code": "CAPTURE_FAILED", "message": "FFmpeg frame extraction failed"})

    img_sha = hashlib.sha256(img_path.read_bytes()).hexdigest()
    source_sha = compute_source_sha256(source_path)
    img_rel = f"captures/{case_id}/{aid}/{img_name}"

    capture = SourceCapture(
        case_id=case_id,
        asset_id=aid,
        source_sha256=source_sha,
        at_ms=payload.at_ms,
        image_relative_path=img_rel,
        image_sha256=img_sha,
        actor=payload.actor,
        note=payload.note,
    )
    session.add(capture)
    session.commit()
    session.refresh(capture)
    return {
        "id": str(capture.id),
        "asset_id": str(aid),
        "at_ms": capture.at_ms,
        "image_url": f"/media/{img_rel}",
        "image_sha256": img_sha,
        "source_sha256": source_sha,
        "note": capture.note,
    }


@router.get("/captures", response_model=List[dict])
def list_captures(case_id: UUID, session: Session = Depends(get_session)):
    _require_case(case_id, session)
    rows = session.exec(select(SourceCapture).where(SourceCapture.case_id == case_id)).all()
    return [
        {
            "id": str(c.id),
            "asset_id": str(c.asset_id),
            "at_ms": c.at_ms,
            "image_url": f"/media/{c.image_relative_path}",
            "image_sha256": c.image_sha256,
            "note": c.note,
            "created_at": c.created_at.isoformat(),
        }
        for c in rows
    ]


# ---------------------------------------------------------------------------
# Session Report
# ---------------------------------------------------------------------------


@router.get("/reports/draft")
def get_session_report_draft(case_id: UUID, session: Session = Depends(get_session)):
    """
    Deterministic structured report from actual observations, captures, and
    review decisions. No AI narrative (that requires a validated provider and
    is not fabricated here). Each finding links to its source timestamp.
    """
    _require_case(case_id, session)
    from app.models import Case

    case = session.get(Case, case_id)
    assets = session.exec(select(VideoAsset).where(VideoAsset.case_id == case_id)).all()
    asset_map = {a.id: a for a in assets}

    # Temporal observations from latest temporal job per asset
    temporal_obs = []
    for a in assets:
        latest = session.exec(
            select(ProcessingJob)
            .where(
                ProcessingJob.case_id == case_id,
                ProcessingJob.asset_id == a.id,
                ProcessingJob.mode == "temporal",
                ProcessingJob.status.in_(("completed", "partial")),
            )
            .order_by(ProcessingJob.created_at.desc())
        ).first()
        if latest:
            rows = session.exec(select(TemporalObservation).where(TemporalObservation.job_id == latest.id)).all()
            for o in rows:
                kind = o.evidence_kind or classify_provider(o.provider)
                temporal_obs.append({
                    "asset_id": str(a.id),
                    "recording": a.original_filename,
                    "start_ms": o.start_ms,
                    "end_ms": o.end_ms,
                    "description": o.description,
                    "activity": o.activity_candidate,
                    "visibility": o.visibility,
                    # PR #30 P0: full provenance per finding — a consumer can
                    # always tell model output from fixtures or pixel events.
                    "evidence_kind": kind,
                    "provider": o.provider,
                    "model": o.model,
                    "uncertainty_note": o.uncertainty_note,
                    "observation_id": str(o.id),
                })
    temporal_obs.sort(key=lambda x: x["start_ms"])
    qa_fixture_present = any(f["evidence_kind"] == EVIDENCE_QA_FIXTURE for f in temporal_obs)

    captures = session.exec(select(SourceCapture).where(SourceCapture.case_id == case_id)).all()
    decisions = session.exec(select(ReviewDecision).where(ReviewDecision.case_id == case_id)).all()
    checkpoints = session.exec(select(CheckpointInstance).where(CheckpointInstance.case_id == case_id)).all()

    return {
        "case_id": str(case_id),
        "case_title": case.title if case else "Unknown",
        "generated_at": _now().isoformat(),
        "status": "simulation_review_draft",
        "findings": temporal_obs,
        "captures": [
            {"asset_id": str(c.asset_id), "at_ms": c.at_ms, "image_url": f"/media/{c.image_relative_path}", "note": c.note}
            for c in captures
        ],
        "review_decisions": [
            {"checkpoint_id": str(d.checkpoint_id), "decision": d.decision, "note": d.note, "revision": d.revision}
            for d in decisions
        ],
        "checkpoints": [
            {"id": str(cp.id), "status": cp.status, "start_ms": cp.start_ms} for cp in checkpoints
        ],
        "source_hashes": {str(a.id): a.source_sha256 for a in assets if a.source_sha256},
        "qa_fixture_present": qa_fixture_present,
        "provenance_note": (
            "Each finding carries evidence_kind: live_model (configured provider call), "
            "deterministic (local FFmpeg pixel/audio analysis), human (reviewer entry) or "
            "qa_fixture (local test double). QA fixtures are never AI citations."
        ),
        "disclaimer": "Simulation review draft — observations are model-generated or deterministic pixel events; not clinical findings.",
    }


def _render_markdown_report(report: dict) -> str:
    """Human-readable educational report. Honest by construction: every
    finding carries its provenance kind; QA fixtures are labelled inline."""
    lines: list[str] = []
    lines.append(f"# Session Review Report — {report.get('case_title', 'Case')}")
    lines.append("")
    lines.append(f"- Status: `{report.get('status')}`")
    lines.append(f"- Generated: {report.get('generated_at')}")
    lines.append(f"- Case ID: `{report.get('case_id')}`")
    lines.append("")
    lines.append(f"> {report.get('disclaimer')}")
    if report.get("qa_fixture_present"):
        lines.append("")
        lines.append("> **QA fixtures present:** findings marked `qa_fixture` were produced by a local test double, not a live model call. They are never counted as AI evidence.")
    lines.append("")
    lines.append("## Temporal findings")
    findings = report.get("findings", [])
    if not findings:
        lines.append("_No temporal observations recorded yet._")
    for f_ in findings:
        span = f"{f_['start_ms'] / 1000:.1f}s - {f_['end_ms'] / 1000:.1f}s"
        kind = f_.get("evidence_kind", "unknown")
        lines.append("")
        lines.append(f"### {span} — {f_.get('activity') or 'activity not stated'} (`{kind}`)")
        lines.append(f"- Recording: {f_.get('recording')} (asset `{f_.get('asset_id')[:8]}…`)")
        lines.append(f"- Visibility: {f_.get('visibility')}")
        lines.append(f"- Observation: {f_.get('description')}")
        if f_.get("uncertainty_note"):
            lines.append(f"- Uncertainty: {f_['uncertainty_note']}")
        lines.append(f"- Provider: {f_.get('provider')} / model {f_.get('model')}")
        lines.append(f"- Observation ID: `{f_.get('observation_id')}`")
    lines.append("")
    lines.append("## Source captures")
    captures = report.get("captures", [])
    if not captures:
        lines.append("_No captures taken during review._")
    for cap in captures:
        note = f" — {cap['note']}" if cap.get("note") else ""
        lines.append(f"- {cap['at_ms'] / 1000:.1f}s on asset `{cap['asset_id'][:8]}…`{note} ({cap['image_url']})")
    lines.append("")
    lines.append("## Review decisions")
    decisions = report.get("review_decisions", [])
    if not decisions:
        lines.append("_No checkpoint decisions recorded._")
    for d in decisions:
        note = f" — {d['note']}" if d.get("note") else ""
        lines.append(f"- Checkpoint `{d['checkpoint_id'][:8]}…`: **{d['decision']}** (rev {d['revision']}){note}")
    lines.append("")
    lines.append("## Checkpoints")
    cps = report.get("checkpoints", [])
    if not cps:
        lines.append("_No checkpoints defined._")
    for cp in cps:
        lines.append(f"- `{cp['id'][:8]}…` at {cp['start_ms'] / 1000:.1f}s: {cp['status']}")
    lines.append("")
    lines.append("## Source integrity (SHA-256)")
    for aid, sha in report.get("source_hashes", {}).items():
        lines.append(f"- Asset `{aid[:8]}…`: `{sha}`")
    if report.get("provenance_note"):
        lines.append("")
        lines.append(f"_{report['provenance_note']}_")
    lines.append("")
    return "\n".join(lines)


@router.get("/reports/draft/markdown")
def get_session_report_markdown(case_id: UUID, session: Session = Depends(get_session)):
    """Human-readable educational report (Markdown). Same deterministic
    payload as the JSON draft, rendered for people."""
    _require_case(case_id, session)
    report = get_session_report_draft(case_id, session)
    from fastapi import Response

    return Response(
        content=_render_markdown_report(report),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'inline; filename="sutryn-report-{case_id}.md"'},
    )


class SaveReportRequest(BaseModel):
    actor: str = Field(default="local_reviewer", max_length=64)


@router.post("/reports/save", response_model=dict, status_code=201)
def save_session_report_revision(
    case_id: UUID,
    payload: SaveReportRequest | None = None,
    session: Session = Depends(get_session),
):
    """Persist an IMMUTABLE revision of the current report draft. Later
    evidence or decisions produce NEW revisions; saved ones never change."""
    _require_case(case_id, session)
    snapshot = get_session_report_draft(case_id, session)
    latest = session.exec(
        select(SessionReportRevision)
        .where(SessionReportRevision.case_id == case_id)
        .order_by(SessionReportRevision.revision_no.desc())
    ).first()
    revision_no = (latest.revision_no if latest else 0) + 1
    actor = payload.actor if payload and payload.actor else "local_reviewer"
    rev = SessionReportRevision(
        case_id=case_id,
        revision_no=revision_no,
        snapshot_json=json.dumps(snapshot, default=str),
        actor=actor,
    )
    session.add(rev)
    session.commit()
    session.refresh(rev)
    return {
        "id": str(rev.id),
        "revision_no": revision_no,
        "created_at": rev.created_at.isoformat(),
        "actor": actor,
    }


@router.get("/reports/revisions", response_model=List[dict])
def list_report_revisions(case_id: UUID, session: Session = Depends(get_session)):
    _require_case(case_id, session)
    rows = session.exec(
        select(SessionReportRevision)
        .where(SessionReportRevision.case_id == case_id)
        .order_by(SessionReportRevision.revision_no.desc())
    ).all()
    return [
        {
            "id": str(r.id),
            "revision_no": r.revision_no,
            "actor": r.actor,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/reports/revisions/{revision_no}", response_model=dict)
def get_report_revision(case_id: UUID, revision_no: int, session: Session = Depends(get_session)):
    _require_case(case_id, session)
    rev = session.exec(
        select(SessionReportRevision)
        .where(SessionReportRevision.case_id == case_id, SessionReportRevision.revision_no == revision_no)
    ).first()
    if not rev:
        raise HTTPException(404, detail={"code": "NOT_FOUND", "message": f"Revision {revision_no} not found"})
    return json.loads(rev.snapshot_json)
