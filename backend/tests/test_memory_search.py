from __future__ import annotations

"""
Automated tests for Issue #7 (SUT-06) — Case-Scoped Memory Engine, FTS5 retrieval,
source-linked seek citations, content-dependent scene events, and AI provider states.
"""

import io
from uuid import UUID

from sqlmodel import Session

from app.models import ProcessingJob
from app.services.media_processor import run_processing_job
from app.services.providers import (
    FrameEnvelope,
    InferenceObservation,
    InferenceResult,
    MultimodalInferenceProvider,
)
from tests.conftest import (
    read_video_proc_laparoscopic,
    read_video_proc_thoracic,
)


def _create_case(client, title: str):
    return client.post("/api/cases", json={"title": title}).json()


def _upload(client, case_id: str, filename: str, data: bytes):
    return client.post(
        f"/api/cases/{case_id}/assets",
        files={"file": (filename, io.BytesIO(data), "video/mp4")},
    ).json()["asset"]


# ---------------------------------------------------------------------------
# 1. Content-dependent retrieval across two distinct recordings (no hardcoded timestamps)
# ---------------------------------------------------------------------------


def test_content_dependent_scene_events_and_fts5_search_across_two_clips(client):
    """
    Two distinct synthetic procedural clips produce different source-derived timestamps:
      - Clip 1 (12s): scene transitions at 4000ms (bright) and 8000ms (dark)
      - Clip 2 (10s): single scene transition at 6000ms (bright) — NO dark transition
    Filenames are NEVER indexed as evidence.
    """
    case_lap = _create_case(client, "Laparoscopic Training Sim")
    case_thor = _create_case(client, "Thoracic Training Sim")

    asset_lap = _upload(
        client,
        case_lap["id"],
        "sutryn_sim_procedure_laparoscopic_12s.mp4",
        read_video_proc_laparoscopic(),
    )
    asset_thor = _upload(
        client,
        case_thor["id"],
        "sutryn_sim_procedure_thoracic_10s.mp4",
        read_video_proc_thoracic(),
    )

    # Process both recordings (auto-indexes into SQLite FTS5)
    j_lap = client.post(
        f"/api/cases/{case_lap['id']}/assets/{asset_lap['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 20},
    ).json()
    j_thor = client.post(
        f"/api/cases/{case_thor['id']}/assets/{asset_thor['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 20},
    ).json()
    assert client.get(f"/api/cases/{case_lap['id']}/jobs/{j_lap['id']}").json()["status"] == "completed"
    assert client.get(f"/api/cases/{case_thor['id']}/jobs/{j_thor['id']}").json()["status"] == "completed"

    # Memory status reports SQLite FTS5 active with deterministic events & 0 AI observations
    st_lap = client.get(f"/api/cases/{case_lap['id']}/memory/status").json()
    assert st_lap["provider"] == "sqlite_fts5_local"
    assert st_lap["state"] == "partial"
    assert st_lap["ai_observations_count"] == 0
    assert st_lap["deterministic_events_count"] >= 3  # 2 scene_events + 1 audio_track
    assert "scene_event" in st_lap["enabled_modalities"]

    # Query Clip 1 for "dark low-luminance" -> must hit 8000ms (NOT 4000ms or 6000ms!)
    res_lap_dark = client.post(
        f"/api/cases/{case_lap['id']}/memory/search",
        json={"query": "dark low-luminance", "mode": "visual"},
    ).json()
    assert res_lap_dark["status"] == "ok"
    assert len(res_lap_dark["hits"]) >= 1
    top = res_lap_dark["hits"][0]
    assert top["source_asset_id"] == asset_lap["id"]
    assert 7800 <= top["start_ms"] <= 8200
    assert top["relevance_is_not_truth"] is True
    assert top["model_generated"] is False
    assert top["artifact_url"].startswith("/media/derived/")
    assert top["recording_filename"] == "sutryn_sim_procedure_laparoscopic_12s.mp4"

    # Query Clip 2 for "bright high-luminance" -> must hit 6000ms (content-dependent!)
    res_thor_bright = client.post(
        f"/api/cases/{case_thor['id']}/memory/search",
        json={"query": "bright high-luminance", "mode": "visual"},
    ).json()
    assert res_thor_bright["status"] == "ok"
    assert 5800 <= res_thor_bright["hits"][0]["start_ms"] <= 6200
    assert res_thor_bright["hits"][0]["source_asset_id"] == asset_thor["id"]

    # Query Clip 2 for "dark low-luminance" -> must return no_evidence_found (Clip 2 has NO dark cut)
    res_thor_dark = client.post(
        f"/api/cases/{case_thor['id']}/memory/search",
        json={"query": "dark low-luminance", "mode": "visual"},
    ).json()
    assert res_thor_dark["status"] == "no_evidence_found"
    assert res_thor_dark["hits"] == []
    assert "does not prove" in res_thor_dark["message"].lower()

    # Filenames must NEVER drive search hits
    res_filename = client.post(
        f"/api/cases/{case_lap['id']}/memory/search",
        json={"query": "laparoscopic", "mode": "multimodal"},
    ).json()
    assert res_filename["status"] == "no_evidence_found"
    assert res_filename["hits"] == []


# ---------------------------------------------------------------------------
# 2. Model-generated observations persisted separately, indexed, searchable,
#    and strictly isolated per case (using an injected contract test provider)
# ---------------------------------------------------------------------------


class _StubGroundedMultimodalProvider(MultimodalInferenceProvider):
    """Test double verifying real storage/indexing contract for model-generated observations."""

    @property
    def name(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return True

    def analyze(self, frames: list[FrameEnvelope], audio_relative_path: str | None = None) -> InferenceResult:
        # P0-1: a test double stamps its own provenance at the boundary.
        obs = []
        for f in frames:
            if f.source_media_time_ms == 4000:
                obs.append(
                    InferenceObservation(
                        source_media_time_ms=4000,
                        end_media_time_ms=6000,
                        summary="Visible high-contrast critical view anatomical exposure checkpoint frame.",
                        modality="ai_observation",
                        model_name="gemini-2.5-flash",
                        uncertainty_note="Still-frame visual description only; confirm anatomical landmarks on live video.",
                    )
                )
            elif f.source_media_time_ms == 8000:
                obs.append(
                    InferenceObservation(
                        source_media_time_ms=8000,
                        end_media_time_ms=10000,
                        summary="Visible hemostasis verification and closure check frame.",
                        modality="ai_observation",
                        model_name="gemini-2.5-flash",
                        uncertainty_note="Single-frame check cannot independently guarantee clinical hemostasis.",
                    )
                )
        return InferenceResult(
            provider="gemini",
            evidence_kind="qa_fixture",
            model_name="gemini-2.5-flash",
            status="completed",
            message=f"Generated {len(obs)} test-provider observations.",
            observations=obs,
        )


class _FailingProvider(MultimodalInferenceProvider):
    @property
    def name(self) -> str:
        return "gemini"

    def is_configured(self) -> bool:
        return True

    def analyze(self, frames: list[FrameEnvelope], audio_relative_path: str | None = None) -> InferenceResult:
        return InferenceResult(
            provider="gemini",
            evidence_kind="qa_fixture",
            model_name="gemini-2.5-flash",
            status="failed",
            message="Simulated upstream provider outage (503 Service Unavailable).",
            observations=[],
        )


def test_model_generated_observation_persistence_search_and_case_isolation(client):
    case_a = _create_case(client, "AI Indexed Case A")
    case_b = _create_case(client, "Isolated Case B")

    asset_a = _upload(client, case_a["id"], "lap.mp4", read_video_proc_laparoscopic())
    asset_b = _upload(client, case_b["id"], "thor.mp4", read_video_proc_thoracic())

    # Obtain the same in-memory SQLite engine used by TestClient
    from app.db import get_session
    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    # Create a ProcessingJob for Case A and run with the grounded AI provider test double
    job_a = ProcessingJob(
        case_id=UUID(case_a["id"]),
        asset_id=UUID(asset_a["id"]),
        sampling_fps=0.5,
        max_frames=10,
    )
    req_session.add(job_a)
    req_session.commit()
    req_session.refresh(job_a)

    run_processing_job(job_a.id, lambda: Session(bind), provider=_StubGroundedMultimodalProvider())

    # Process Case B normally (without AI observations)
    client.post(
        f"/api/cases/{case_b['id']}/assets/{asset_b['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 10},
    )

    # Confirm AI observations stored separately from deterministic observations
    ai_obs = client.get(
        f"/api/cases/{case_a['id']}/assets/{asset_a['id']}/observations",
        params={"modality": "ai_observation"},
    ).json()
    assert len(ai_obs) == 2
    assert all(o["provider"] == "gemini" for o in ai_obs)

    # PR #30 P0: this run used an injected mock provider with no configured
    # key — it is honestly classified as QA-fixture evidence, NOT AI output.
    # The case stays searchable, but never counts as model-generated citations.
    st_a = client.get(f"/api/cases/{case_a['id']}/memory/status").json()
    assert st_a["state"] == "partial"
    assert st_a["ai_observations_count"] == 0
    assert st_a["qa_fixture_count"] == 2

    # Search Case A for "hemostasis" -> exact hit at 8000ms with explicit
    # qa_fixture provenance, never marked model_generated
    hit_res = client.post(
        f"/api/cases/{case_a['id']}/memory/search",
        json={"query": "hemostasis closure", "mode": "visual"},
    ).json()
    assert hit_res["status"] == "ok"
    assert len(hit_res["hits"]) == 1
    hit = hit_res["hits"][0]
    assert hit["source_asset_id"] == asset_a["id"]
    assert hit["start_ms"] == 8000
    assert hit["end_ms"] == 10000
    assert hit["evidence_kind"] == "qa_fixture"
    assert hit["model_generated"] is False
    assert hit["provider"] == "gemini"
    assert "gemini-2.5-flash" in hit["model_metadata"]
    assert hit["uncertainty_note"] is not None
    assert hit["relevance_is_not_truth"] is True

    # Cross-case isolation: Case B must NEVER see Case A's "hemostasis" hit
    leak_check = client.post(
        f"/api/cases/{case_b['id']}/memory/search",
        json={"query": "hemostasis", "mode": "multimodal"},
    ).json()
    assert leak_check["status"] == "no_evidence_found"
    assert leak_check["hits"] == []

    # Idempotent re-index must not duplicate documents
    re_st = client.post(f"/api/cases/{case_a['id']}/memory/index", json={}).json()
    assert re_st["indexed_document_count"] == st_a["indexed_document_count"]

    # Excerpt endpoint works within Case A and 404s across Case B
    ex_ok = client.get(
        f"/api/cases/{case_a['id']}/memory/excerpt",
        params={"asset_id": asset_a["id"], "start_ms": 8000, "end_ms": 10000},
    )
    assert ex_ok.status_code == 200
    ex_cross = client.get(
        f"/api/cases/{case_b['id']}/memory/excerpt",
        params={"asset_id": asset_a["id"], "start_ms": 8000, "end_ms": 10000},
    )
    assert ex_cross.status_code == 404

    try:
        next(session_gen)
    except StopIteration:
        pass


# ---------------------------------------------------------------------------
# 3. Unindexed case, provider outage, and VideoDB unavailable states
# ---------------------------------------------------------------------------


def test_unindexed_case_and_provider_outage_truthful_states(client, monkeypatch):
    from app.config import get_settings

    case = _create_case(client, "Unindexed & Outage Case")

    # Search before any processing -> truthful not_indexed
    res_unindexed = client.post(
        f"/api/cases/{case['id']}/memory/search",
        json={"query": "bleeding", "mode": "multimodal"},
    ).json()
    assert res_unindexed["status"] == "not_indexed"
    assert res_unindexed["hits"] == []

    # VideoDB requested with no API key -> truthful not_configured
    vdb_no_key = client.post(
        f"/api/cases/{case['id']}/memory/search",
        json={"query": "bleeding", "mode": "multimodal", "provider": "videodb"},
    ).json()
    assert vdb_no_key["status"] == "not_configured"
    assert vdb_no_key["hits"] == []

    # VideoDB requested with key set but SDK/service unavailable -> truthful provider_unavailable
    monkeypatch.setenv("VIDEODB_API_KEY", "test-unconfigured-sdk-key")
    get_settings.cache_clear()
    try:
        vdb_unavail = client.post(
            f"/api/cases/{case['id']}/memory/search",
            json={"query": "bleeding", "mode": "multimodal", "provider": "videodb"},
        ).json()
        assert vdb_unavail["status"] == "provider_unavailable"
        assert vdb_unavail["hits"] == []
    finally:
        get_settings.cache_clear()

    # Simulated Gemini outage during processing -> job records ai_inference_status="failed", 0 AI obs
    asset = _upload(client, case["id"], "thor.mp4", read_video_proc_thoracic())
    from app.db import get_session
    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    job = ProcessingJob(
        case_id=UUID(case["id"]),
        asset_id=UUID(asset["id"]),
        sampling_fps=0.5,
        max_frames=10,
    )
    req_session.add(job)
    req_session.commit()
    req_session.refresh(job)
    run_processing_job(job.id, lambda: Session(bind), provider=_FailingProvider())

    job_after = client.get(f"/api/cases/{case['id']}/jobs/{job.id}").json()
    assert job_after["ai_inference_status"] == "failed"
    assert "503" in (job_after["ai_inference_message"] or "")
    ai_obs = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/observations",
        params={"modality": "ai_observation"},
    ).json()
    assert ai_obs == []

    try:
        next(session_gen)
    except StopIteration:
        pass
