from __future__ import annotations

"""
Seed REAL temporal-analysis rows into the LOCAL DEV database for browser QA.

Provenance honesty: the provider is a local test double, and it REPORTS ITSELF
as one — provider name and every observation's uncertainty_note state that this
is a local QA double, never a live Gemini call. Run only against the local
simulation dev DB (sutryn.db). Never against production data.
"""

import json
import sys
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID

from sqlmodel import Session

from app.db import create_db_and_tables, get_engine
from app.models import ProcessingJob
from app.services.context_pipeline import run_temporal_pipeline
from app.services.providers import GeminiMultimodalProvider

CASE_ID = "e6c77a8f-2bd2-4a2d-bdd2-f78e35387063"
ASSET_ID = "ed7cf505-1aac-47ca-b539-f1a2917b10f5"  # royal_society_microrobot_sim_16s.mp4 (16s -> 3 windows)

UNCERTAINTY = "Local QA double output against licensed CC BY 3.0 simulation footage — not a live model call, not a clinical finding."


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


responses = [
    json.dumps({"observations": [
        _obs(0, 4000, "Micro-robot simulation scene from the licensed Royal Society training footage: workspace and manipulation field visible.", "object_manipulation"),
    ]}),
    json.dumps({"observations": [
        _obs(500, 5500, "Simulation continues: controlled micro-manipulation motion across the visible workspace.", "object_manipulation"),
    ]}),
    json.dumps({"observations": [
        _obs(0, 3500, "Final segment of the licensed simulation clip: workspace remains visible, motion settles.", "instrument_handling"),
    ]}),
]

provider = QADoubleProvider(
    max_retries=1,
    retry_backoff_seconds=0.0,
    client_factory=lambda _k: SimpleNamespace(models=_QADoubleModels(responses)),
)

engine = get_engine()
create_db_and_tables()  # same additive migration the server runs on startup
with Session(engine) as session:
    job = ProcessingJob(
        case_id=UUID(CASE_ID),
        asset_id=UUID(ASSET_ID),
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
    if done.status not in ("completed", "partial"):
        sys.exit(1)
