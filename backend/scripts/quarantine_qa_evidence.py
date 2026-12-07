from __future__ import annotations

"""
Quarantine QA-fixture evidence (PR #30 review at 454b850 — P0).

Non-destructive: flags, never deletes.
  - Re-classifies observations whose evidence_kind is missing but whose
    provider marks them as a local QA double (the generic backfill also does
    this; this script is explicit and idempotent).
  - Marks pending checkpoints whose ENTIRE evidence set is QA-fixture output
    as status='quarantined_qa' so they can never be confirmed as genuine
    review candidates and never appear in reports as live findings.

Source captures and other user-created records are left untouched.

Usage (from backend/):  PYTHONPATH=. python scripts/quarantine_qa_evidence.py
"""

import json
import sys
from uuid import UUID

from sqlmodel import Session, select

from app.db import create_db_and_tables, get_engine
from app.evidence import EVIDENCE_QA_FIXTURE
from app.models import TemporalObservation
from app.models_review import CheckpointInstance


def quarantine(engine) -> dict:
    reclassified = 0
    quarantined_checkpoints = 0

    with Session(engine) as session:
        # 1. Explicit re-classification of QA-double provider rows.
        rows = session.exec(select(TemporalObservation)).all()
        for o in rows:
            if not o.evidence_kind and (o.provider or "").startswith("local_qa"):
                o.evidence_kind = EVIDENCE_QA_FIXTURE
                session.add(o)
                reclassified += 1
        session.commit()

        # 2. Quarantine checkpoints whose evidence is entirely QA-fixture output.
        checkpoints = session.exec(select(CheckpointInstance)).all()
        for cp in checkpoints:
            if cp.status != "pending_review":
                continue
            try:
                evidence_ids = json.loads(cp.evidence_ids)
            except (json.JSONDecodeError, TypeError):
                continue
            if not evidence_ids:
                continue
            obs_rows = [
                session.get(TemporalObservation, UUID(eid))
                for eid in evidence_ids
            ]
            obs_rows = [o for o in obs_rows if o is not None]
            if obs_rows and all(o.evidence_kind == EVIDENCE_QA_FIXTURE for o in obs_rows):
                cp.status = "quarantined_qa"
                session.add(cp)
                quarantined_checkpoints += 1
        session.commit()

    return {
        "reclassified_observations": reclassified,
        "quarantined_checkpoints": quarantined_checkpoints,
    }


def main() -> None:
    engine = get_engine()
    create_db_and_tables()  # ensure evidence_kind columns + backfill exist first
    result = quarantine(engine)
    print(f"quarantine complete: {result}")
    if result["quarantined_checkpoints"]:
        print("Checkpoints now carry status 'quarantined_qa' — they are excluded from review and reports.")
    sys.exit(0)


if __name__ == "__main__":
    main()
