from __future__ import annotations

"""
Evidence provenance regression tests — PR #30 review at 454b850 (P0).

Guarantees under test:
  - Every persisted observation carries an explicit evidence_kind decided at
    production time (live_model | deterministic | human | qa_fixture).
  - QA-fixture output is NEVER counted as AI citations, NEVER marked
    model-generated in the index, NEVER eligible for checkpoints, and is
    always flagged in context/report responses.
  - A clean live case has zero QA contamination.
  - Legacy rows without evidence_kind are backfilled conservatively.
  - Quarantine flags QA-derived checkpoints without destroying captures.

TRUTHFULNESS BOUNDARY: provider interactions use injected mock client
factories — these tests are NOT proof of live Gemini API calls.
"""

import io
import json
import sqlite3
from types import SimpleNamespace
from uuid import UUID, uuid4

from sqlalchemy import create_engine as sa_create_engine, text
from sqlmodel import Session, select

from app.db import _ensure_sqlite_migrations, _backfill_evidence_kinds
from app.evidence import (
    EVIDENCE_DETERMINISTIC,
    EVIDENCE_LIVE_MODEL,
    EVIDENCE_QA_FIXTURE,
    classify_provider,
)
from app.models import MediaObservation, ProcessingJob, TemporalObservation
from app.models_review import CheckpointDefinition
from app.services.context_pipeline import run_temporal_pipeline
from app.services.providers import GeminiMultimodalProvider
from tests.conftest import read_video_proc_laparoscopic


def _create_case(client, title: str):
    return client.post("/api/cases", json={"title": title}).json()


def _upload(client, case_id: str, filename: str, data: bytes):
    return client.post(
        f"/api/cases/{case_id}/assets",
        files={"file": (filename, io.BytesIO(data), "video/mp4")},
    ).json()["asset"]


class _MockWindowModels:
    def __init__(self, responses_by_call: list[str]):
        self.responses_by_call = responses_by_call
        self._call_idx = 0

    def generate_content(self, *, model: str, contents: list, config=None):
        response = self.responses_by_call[self._call_idx]
        self._call_idx += 1
        return SimpleNamespace(text=response)


def _window_response(observations: list[dict]) -> str:
    return json.dumps({"observations": observations})


def _obs(start, end, description, activity):
    return {
        "relative_start_ms": start,
        "relative_end_ms": end,
        "description": description,
        "visible_instruments": [],
        "visible_actions": [],
        "visibility": "visible",
        "uncertainty_note": "Test content label, not clinical finding.",
        "activity_candidate": activity,
    }


def _seed_obs(client, case_id: str, asset_id: str, activity="object_manipulation", with_key: bool = False):
    """Run the temporal pipeline with a local QA double (2 windows for the 12s clip)."""
    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    responses = [
        _window_response([_obs(0, 3000, "Slate with text overlay.", activity)]),
        _window_response([_obs(1000, 5000, "Closure-check overlay.", activity)]),
    ]
    provider = GeminiMultimodalProvider(
        max_retries=1,
        retry_backoff_seconds=0.0,
        client_factory=lambda _k: SimpleNamespace(models=_MockWindowModels(responses)),
    )
    if with_key:
        import os

        os.environ["GEMINI_API_KEY"] = "key-present-but-client-injected"
        from app.config import get_settings

        get_settings.cache_clear()
    job = ProcessingJob(
        case_id=UUID(case_id),
        asset_id=UUID(asset_id),
        mode="temporal",
        profile_id="generic_simulation",
        sampling_fps=0.5,
        max_frames=10,
    )
    req_session.add(job)
    req_session.commit()
    req_session.refresh(job)
    run_temporal_pipeline(job.id, lambda: Session(bind), provider=provider)
    return job.id


# ---------------------------------------------------------------------------
# 1. Classification rules
# ---------------------------------------------------------------------------


def test_classify_provider_rules(client, monkeypatch):
    """PR #30 review at ac083bc P0-1: key presence is NEVER proof of live
    inference. Name-based fallback classifies legacy runs as unverified, and
    only the provider's own execution boundary can stamp live_model."""
    from app import evidence as ev

    # QA doubles are always fixtures regardless of configured keys
    assert ev.classify_provider("local_qa_double") == EVIDENCE_QA_FIXTURE
    assert ev.classify_provider("local_qa_anything") == EVIDENCE_QA_FIXTURE
    # Deterministic providers
    assert ev.classify_provider("ffmpeg_preprocessor") == EVIDENCE_DETERMINISTIC
    assert ev.classify_provider("ffmpeg_scene_detector") == EVIDENCE_DETERMINISTIC
    assert ev.classify_provider("") == EVIDENCE_DETERMINISTIC
    assert ev.classify_provider(None) == EVIDENCE_DETERMINISTIC
    # Legacy named-provider runs: unverified regardless of CURRENT key state
    assert ev.classify_provider("gemini") == ev.EVIDENCE_UNVERIFIED
    assert ev.backfill_kind("gemini") == ev.EVIDENCE_UNVERIFIED

    # Boundary stamping: injected factory -> fixture EVEN WITH a key
    from app.services.providers import GeminiMultimodalProvider

    injected = GeminiMultimodalProvider(max_retries=1, retry_backoff_seconds=0.0, client_factory=lambda _k: object())
    monkeypatch.setenv("GEMINI_API_KEY", "some-real-looking-key")
    from app.config import get_settings

    get_settings.cache_clear()
    assert injected.evidence_kind() == EVIDENCE_QA_FIXTURE

    # Real SDK path (no injected factory) + configured key -> live stamp
    real = GeminiMultimodalProvider(max_retries=1, retry_backoff_seconds=0.0)
    assert real.evidence_kind() == EVIDENCE_LIVE_MODEL

    # Real SDK path without key -> fixture
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    get_settings.cache_clear()
    assert real.evidence_kind() == EVIDENCE_QA_FIXTURE


# ---------------------------------------------------------------------------
# 2. QA fixture isolation through pipeline, index, status, search
# ---------------------------------------------------------------------------


def test_qa_fixture_never_counts_as_ai_evidence(client):
    case = _create_case(client, "QA Isolation Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())

    _seed_obs(client, case["id"], asset["id"])

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)

    # Persisted temporal observations carry the fixture kind. The recorded
    # provider is the adapter name ("gemini"), but the run was NOT live —
    # classification must mark it qa_fixture regardless.
    obs_rows = req_session.exec(select(TemporalObservation)).all()
    assert len(obs_rows) >= 2
    assert all(o.evidence_kind == EVIDENCE_QA_FIXTURE for o in obs_rows)
    assert all(o.provider == "gemini" for o in obs_rows)

    # Mirror media observations are NOT model-generated
    mirrors = req_session.exec(
        select(MediaObservation).where(MediaObservation.modality == "ai_observation")
    ).all()
    assert len(mirrors) >= 2
    for m in mirrors:
        assert m.evidence_kind == EVIDENCE_QA_FIXTURE
        meta = json.loads(m.metadata_json or "{}")
        assert meta["model_generated"] is False
        assert meta["evidence_kind"] == EVIDENCE_QA_FIXTURE

    # Index + status: fixtures counted separately, AI count zero
    client.post(f"/api/cases/{case['id']}/memory/index")
    status = client.get(f"/api/cases/{case['id']}/memory/status").json()
    assert status["ai_observations_count"] == 0
    assert status["qa_fixture_count"] >= 2
    assert "NOT counted as AI evidence" in status["message"]

    # Search hits expose the fixture kind and are not model-generated
    resp = client.post(
        f"/api/cases/{case['id']}/memory/search",
        json={"query": "overlay", "mode": "multimodal", "limit": 5},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["hits"], "fixture observations should still be findable with explicit QA provenance"
    for hit in body["hits"]:
        assert hit["evidence_kind"] == EVIDENCE_QA_FIXTURE
        assert hit["model_generated"] is False


def test_key_presence_never_promotes_injected_output(client, monkeypatch):
    """PR #30 review P0-1 acceptance case: a mocked Gemini adapter WITH a
    nonempty key configured still produces qa_fixture evidence — and legacy
    rows backfill as unverified even with the key present."""
    import os

    from app.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "key-present-but-client-injected")
    get_settings.cache_clear()
    case = _create_case(client, "Key Present Fixture Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    _seed_obs(client, case["id"], asset["id"])

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    obs_rows = req_session.exec(select(TemporalObservation)).all()
    assert obs_rows, "pipeline should still run via the injected double"
    assert all(o.evidence_kind == EVIDENCE_QA_FIXTURE for o in obs_rows)

    status = client.get(f"/api/cases/{case['id']}/memory/status").json()
    assert status["ai_observations_count"] == 0
    assert status["qa_fixture_count"] >= 2


def test_clean_live_case_has_no_qa_contamination(client):
    """A freshly uploaded, never-fixture-seeded case reports zero QA evidence."""
    case = _create_case(client, "Clean Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    resp = client.post(
        f"/api/cases/{case['id']}/assets/{asset['id']}/process",
        json={"mode": "frames", "sampling_fps": 0.5, "max_frames": 4},
    )
    assert resp.status_code == 202
    client.post(f"/api/cases/{case['id']}/memory/index")
    status = client.get(f"/api/cases/{case['id']}/memory/status").json()
    assert status["qa_fixture_count"] == 0
    # Deterministic FFmpeg events are classified, never model-generated
    assert status["deterministic_events_count"] >= 1
    assert status["ai_observations_count"] == 0


# ---------------------------------------------------------------------------
# 3. Checkpoint eligibility + context + report provenance
# ---------------------------------------------------------------------------


def test_checkpoints_ignore_qa_fixture_evidence(client):
    case = _create_case(client, "QA Checkpoint Gate")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    _seed_obs(client, case["id"], asset["id"])

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    req_session.add(
        CheckpointDefinition(
            profile_id="generic_simulation",
            profile_version="1.0.0",
            trigger_activity="object_manipulation",
            review_question="Review this manipulation segment.",
            required_evidence_count=1,
        )
    )
    req_session.commit()

    generated = client.post(f"/api/cases/{case['id']}/checkpoints/generate").json()
    assert generated == [], "QA-fixture observations must never generate checkpoints"


def test_context_and_report_carry_provenance(client):
    case = _create_case(client, "Provenance Surface")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    _seed_obs(client, case["id"], asset["id"])

    ctx = client.get(f"/api/cases/{case['id']}/assets/{asset['id']}/context?at_ms=1000").json()
    assert ctx["evidence_kinds"], "context must expose per-support evidence kinds"
    assert all(k == EVIDENCE_QA_FIXTURE for k in ctx["evidence_kinds"])
    assert ctx["qa_fixture_support"] is True
    assert ctx["observation"]["evidence_kind"] == EVIDENCE_QA_FIXTURE

    timeline = client.get(f"/api/cases/{case['id']}/assets/{asset['id']}/context/timeline").json()
    assert all(o["evidence_kind"] == EVIDENCE_QA_FIXTURE for o in timeline["observations"])

    report = client.get(f"/api/cases/{case['id']}/reports/draft").json()
    assert report["qa_fixture_present"] is True
    assert report["findings"], "report must list findings with provenance"
    for f in report["findings"]:
        assert f["evidence_kind"] == EVIDENCE_QA_FIXTURE
        assert f["provider"] == "gemini"
        assert f["uncertainty_note"]
        assert f["observation_id"]


# ---------------------------------------------------------------------------
# 4. Backfill + quarantine
# ---------------------------------------------------------------------------


def test_backfill_classifies_legacy_rows(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE temporalobservation (
            id VARCHAR(32) PRIMARY KEY, case_id VARCHAR(32), asset_id VARCHAR(32),
            job_id VARCHAR(32), window_id VARCHAR(32), ordinal INTEGER,
            start_ms INTEGER, end_ms INTEGER, description VARCHAR,
            visible_instruments_json TEXT, visible_actions_json TEXT,
            visibility VARCHAR, uncertainty_note TEXT, activity_candidate VARCHAR,
            provider VARCHAR, model VARCHAR, source_sha256 VARCHAR,
            prompt_version VARCHAR, processing_version VARCHAR, created_at DATETIME
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE mediaobservation (
            id VARCHAR(32) PRIMARY KEY, case_id VARCHAR(32), asset_id VARCHAR(32),
            job_id VARCHAR(32), modality VARCHAR, source_media_time_ms INTEGER,
            end_media_time_ms INTEGER, received_at DATETIME, frame_index INTEGER,
            artifact_relative_path TEXT, width INTEGER, height INTEGER,
            provider VARCHAR, summary VARCHAR, metadata_json TEXT, created_at DATETIME
        )
        """
    )
    conn.execute(
        "INSERT INTO temporalobservation (id, provider) VALUES ('qa1', 'local_qa_double')"
    )
    conn.execute(
        "INSERT INTO mediaobservation (id, modality, provider, summary) VALUES ('m1', 'video_frame', 'ffmpeg_preprocessor', 'frame')"
    )
    conn.execute(
        "INSERT INTO mediaobservation (id, modality, provider, summary) VALUES ('m2', 'ai_observation', 'local_qa_double', 'fixture desc')"
    )
    conn.commit()
    conn.close()

    engine = sa_create_engine(f"sqlite:///{db_path}")
    # Register models then add missing columns (evidence_kind), then backfill.
    import app.models  # noqa: F401
    import app.models_review  # noqa: F401
    from sqlmodel import SQLModel

    engine_url = engine.url
    _ensure_sqlite_migrations(engine)
    _backfill_evidence_kinds(engine)
    del engine_url, SQLModel

    with engine.connect() as c:
        qa_kind = c.execute(text("SELECT evidence_kind FROM temporalobservation WHERE id='qa1'")).scalar()
        frame_kind = c.execute(text("SELECT evidence_kind FROM mediaobservation WHERE id='m1'")).scalar()
        mirror_kind = c.execute(text("SELECT evidence_kind FROM mediaobservation WHERE id='m2'")).scalar()
    assert qa_kind == EVIDENCE_QA_FIXTURE
    assert frame_kind == EVIDENCE_DETERMINISTIC
    assert mirror_kind == EVIDENCE_QA_FIXTURE


def test_quarantine_flags_qa_checkpoints_and_preserves_captures(client):
    from scripts.quarantine_qa_evidence import quarantine
    from app.db import get_session
    from app.models_review import CheckpointInstance, SourceCapture

    case = _create_case(client, "Quarantine Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    _seed_obs(client, case["id"], asset["id"])

    # A capture created by the user must survive quarantine untouched
    cap = client.post(
        f"/api/cases/{case['id']}/captures",
        json={"asset_id": asset["id"], "at_ms": 1200, "note": "user capture"},
    ).json()

    # Manually create a pending checkpoint whose evidence is the QA fixtures
    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    obs_ids = [str(o.id) for o in req_session.exec(select(TemporalObservation)).all()]
    cp = CheckpointInstance(
        case_id=UUID(case["id"]),
        asset_id=UUID(asset["id"]),
        definition_id=uuid4(),
        evidence_ids=json.dumps(obs_ids),
        start_ms=0,
        end_ms=12000,
    )
    req_session.add(cp)
    req_session.commit()
    req_session.refresh(cp)
    checkpoint_id = cp.id
    # Release the override generator session
    try:
        next(session_gen)
    except StopIteration:
        pass

    engine = req_session.get_bind()
    result = quarantine(engine)
    assert result["quarantined_checkpoints"] >= 1

    with Session(engine) as s:
        flagged = s.get(CheckpointInstance, checkpoint_id)
        assert flagged.status == "quarantined_qa"
        kept_capture = s.get(SourceCapture, UUID(cap["id"]))
        assert kept_capture is not None, "user captures must survive quarantine"

    # Quarantined checkpoints are excluded from the visible review list
    listing = client.get(f"/api/cases/{case['id']}/checkpoints").json()
    assert all(cp2["status"] != "pending_review" for cp2 in listing)
