from __future__ import annotations

"""
Seed honestly-labelled QA-fixture temporal rows into an EXPLICITLY NAMED local
dev case, for browser QA only.

Provenance honesty (PR #30 review at 454b850 — P0):
  - The provider self-reports as a local QA double (`local_qa_double`); every
    observation's evidence_kind is `qa_fixture` and its uncertainty_note says
    this is not a live model call. QA fixtures are NEVER counted as AI
    citations and NEVER generate checkpoints.
  - OPT-IN ONLY: the target case id must be passed explicitly with
    --case-id and --confirm-qa-fixture. Refuses to touch any other case, and
    refuses to run when GEMINI_API_KEY is configured (a live provider must
    never be shadowed by a fixture).

Usage (from backend/):
  PYTHONPATH=. python scripts/seed_dev_temporal_qa.py \
      --case-id <uuid> --asset-id <uuid> --confirm-qa-fixture
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID

from sqlmodel import Session

from app.config import get_settings
from app.db import create_db_and_tables, get_engine
from app.models import ProcessingJob, VideoAsset
from app.services.context_pipeline import run_temporal_pipeline
from app.services.providers import GeminiMultimodalProvider

UNCERTAINTY = "QA fixture: local test-double output — NOT a live model call, not evidence, not a clinical finding."

RECOMMENDED_ASSET = "royal_society_microrobot_sim_16s.mp4"  # 16s -> 3 windows; asset must be passed explicitly


class _QADoubleModels:
    def __init__(self, responses):
        self._responses = responses
        self._idx = 0

    def generate_content(self, *, model, contents, config=None):
        r = self._responses[self._idx]
        self._idx += 1
        return SimpleNamespace(text=r)


class QADoubleProvider(GeminiMultimodalProvider):
    """Same validation/retry pipeline, but truthfully labelled as a local QA double."""

    @property
    def name(self) -> str:
        return "local_qa_double"


def _obs(start, end, description, activity):
    return {
        "relative_start_ms": start,
        "relative_end_ms": end,
        "description": description,
        "visible_instruments": [],
        "visible_actions": [],
        "visibility": "visible",
        "uncertainty_note": UNCERTAINTY,
        "activity_candidate": activity,
    }


def _build_responses(asset_filename: str):
    scene = f"licensed simulation footage ({asset_filename})" if asset_filename else "the licensed simulation footage"
    return [
        json.dumps({"observations": [
            _obs(0, 4000, f"Micro-robot simulation scene from the {scene}: workspace and manipulation field visible.", "object_manipulation"),
        ]}),
        json.dumps({"observations": [
            _obs(500, 5500, f"Simulation continues: controlled micro-manipulation motion across the visible workspace ({scene}).", "object_manipulation"),
        ]}),
        json.dumps({"observations": [
            _obs(0, 3500, f"Final segment of the {scene}: workspace remains visible, motion settles.", "instrument_handling"),
        ]}),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case-id", required=True, help="Explicit QA case UUID — never inferred")
    parser.add_argument("--asset-id", required=True, help="Explicit QA asset UUID")
    parser.add_argument("--confirm-qa-fixture", action="store_true", help="Required acknowledgement that this writes qa_fixture evidence")
    args = parser.parse_args()

    if not args.confirm_qa_fixture:
        print("REFUSED: pass --confirm-qa-fixture to acknowledge this writes QA-fixture (non-AI) evidence.")
        sys.exit(2)
    if get_settings().gemini_api_key.strip():
        print("REFUSED: GEMINI_API_KEY is configured — fixtures must never shadow a live provider.")
        sys.exit(2)

    case_id = UUID(args.case_id)
    asset_id = UUID(args.asset_id)

    engine = get_engine()
    create_db_and_tables()  # same additive migration the server runs on startup
    with Session(engine) as session:
        asset = session.get(VideoAsset, asset_id)
        if asset is None or asset.case_id != case_id:
            print(f"REFUSED: asset {asset_id} not found in case {case_id}.")
            sys.exit(2)
        asset_filename = asset.original_filename

    provider = QADoubleProvider(
        max_retries=1,
        retry_backoff_seconds=0.0,
        client_factory=lambda _k: SimpleNamespace(models=_QADoubleModels(_build_responses(asset_filename))),
    )

    with Session(engine) as session:
        job = ProcessingJob(
            case_id=case_id,
            asset_id=asset_id,
            mode="temporal",
            profile_id="generic_simulation",
            sampling_fps=0.5,
            max_frames=10,
            created_at=datetime.now(timezone.utc),
        )
        session.add(job)
        session.commit()
        session.refresh(job)
        job_id = job.id

    run_temporal_pipeline(job_id, lambda: Session(engine), provider=provider)

    with Session(engine) as session:
        done = session.get(ProcessingJob, job_id)
        print(f"job={job_id} status={done.status} windows={done.windows_completed}/{done.windows_total} coverage={done.coverage_status}")
        print("All observations carry evidence_kind='qa_fixture' — they will not count as AI citations.")
        if done.status not in ("completed", "partial"):
            sys.exit(1)


if __name__ == "__main__":
    main()
