from __future__ import annotations

"""
Contract & integration tests for the Gemini multimodal observation pipeline (Phase 2).

IMPORTANT TRUTHFULNESS BOUNDARY:
  These automated tests inject a mocked `google-genai` client via `client_factory`
  so CI/local runs without `GEMINI_API_KEY` verify the real SDK payload construction
  (`google.genai.types.Part.from_bytes` JPEG + WAV), JSON schema parsing, retry/outage
  handling, SQLite persistence, FTS5 indexing, natural-language retrieval, and strict
  cross-case isolation.
  They are MOCKED-SDK CONTRACT TESTS — NOT proof of live Gemini API calls.
  When `GEMINI_API_KEY` is absent in the real application, `GeminiMultimodalProvider`
  truthfully returns `status="not_configured"` with zero fabricated observations.
"""

import io
import json
from types import SimpleNamespace
from uuid import UUID

from sqlmodel import Session

from app.models import ProcessingJob
from app.services.media_processor import run_processing_job
from app.services.providers import GeminiMultimodalProvider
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


class _MockGenAIModels:
    """Mocked google-genai `client.models` verifying real Part.from_bytes payloads."""

    def __init__(self, responses_by_ts: dict[int, dict], audio_segments: list[dict] | None = None, fail_once_ts: int | None = None):
        self.responses_by_ts = responses_by_ts
        self.audio_segments = audio_segments or []
        self.fail_once_ts = fail_once_ts
        self.calls: list[dict] = []
        self._failed_once = False

    def generate_content(self, *, model: str, contents: list, config=None):
        part = contents[0]
        prompt_text = str(contents[1])
        mime_type = getattr(getattr(part, "inline_data", None), "mime_type", None)
        data_bytes = getattr(getattr(part, "inline_data", None), "data", b"")

        self.calls.append({"model": model, "mime_type": mime_type, "byte_len": len(data_bytes or b"")})

        if mime_type == "audio/wav":
            return SimpleNamespace(text=json.dumps({"segments": self.audio_segments}))

        # Extract source timestamp from prompt
        ts_ms = 0
        for token in prompt_text.split():
            if token.endswith("ms."):
                ts_ms = int(token[:-3])
                break

        if self.fail_once_ts is not None and ts_ms == self.fail_once_ts and not self._failed_once:
            self._failed_once = True
            raise RuntimeError("Transient 503 upstream timeout")

        payload = self.responses_by_ts.get(
            ts_ms,
            {
                "description": "Training slate visible with no surgical instrument in view.",
                "visible_instruments": [],
                "visible_actions": [],
                "anatomical_context": "not_visible",
                "supported_event_label": "uncertain",
                "uncertainty_note": "Single still frame; no clinical anatomy confirmed.",
            },
        )
        return SimpleNamespace(text=json.dumps(payload))


def test_gemini_sdk_contract_multimodal_frames_audio_nl_search_and_isolation(client):
    """
    Verifies the real GeminiMultimodalProvider + google-genai types.Part.from_bytes path
    using an injected mock client across two distinct cases/recordings:
      - Structured visual + audio observations persist separately in SQLite
      - Natural-language query retrieves the exact recording + source timestamp
      - Irrelevant queries return no_evidence_found
      - Case B cannot see Case A's model observations
      - Transient 503 triggers retry and succeeds
    """
    case_a = _create_case(client, "Robotic Phantom Demo A")
    case_b = _create_case(client, "Thoracic Training B")

    asset_a = _upload(client, case_a["id"], "clip_alpha.mp4", read_video_proc_laparoscopic())
    asset_b = _upload(client, case_b["id"], "clip_beta.mp4", read_video_proc_thoracic())

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    # Case A mocked Gemini responses (with transient failure on 4000ms to verify retry!)
    models_a = _MockGenAIModels(
        responses_by_ts={
            4000: {
                "description": "A robotic micro-surgical instrument approaches the ophthalmic surgical phantom head.",
                "visible_instruments": ["micro-robotic arm", "needle actuator"],
                "visible_actions": ["robotic instrument approaching surgical phantom"],
                "anatomical_context": "ophthalmic eye-model phantom",
                "supported_event_label": "instrument positioning",
                "uncertainty_note": "Phantom educational model only; not patient tissue.",
            },
            8000: {
                "description": "Operator pauses arm movement during calibration check.",
                "visible_instruments": ["micro-robotic arm"],
                "visible_actions": ["calibration hold"],
                "anatomical_context": "ophthalmic eye-model phantom",
                "supported_event_label": "calibration hold",
                "uncertainty_note": "Single still frame; cannot verify mechanical lock.",
            },
        },
        audio_segments=[
            {
                "start_ms": 2500,
                "end_ms": 5000,
                "text": "Aligning the micro-robotic needle actuator above the phantom eye model.",
                "uncertainty_note": "Automated audio transcription; verify against audio track.",
            }
        ],
        fail_once_ts=4000,
    )

    provider_a = GeminiMultimodalProvider(
        max_frames_per_job=6,
        max_retries=2,
        retry_backoff_seconds=0.0,
        client_factory=lambda _key: SimpleNamespace(models=models_a),
    )

    job_a = ProcessingJob(
        case_id=UUID(case_a["id"]),
        asset_id=UUID(asset_a["id"]),
        sampling_fps=0.5,
        max_frames=6,
    )
    req_session.add(job_a)
    req_session.commit()
    req_session.refresh(job_a)

    run_processing_job(job_a.id, lambda: Session(bind), provider=provider_a)

    # Process Case B with distinct content (no robotic phantom!)
    models_b = _MockGenAIModels(
        responses_by_ts={
            6000: {
                "description": "Thoracic staple line inspection view on synthetic bench model.",
                "visible_instruments": ["endoscopic stapler"],
                "visible_actions": ["staple line inspection"],
                "anatomical_context": "thoracic bench phantom",
                "supported_event_label": "staple inspection",
                "uncertainty_note": "Synthetic training bench only.",
            }
        },
        audio_segments=[],
    )
    provider_b = GeminiMultimodalProvider(
        max_frames_per_job=5,
        max_retries=1,
        retry_backoff_seconds=0.0,
        client_factory=lambda _key: SimpleNamespace(models=models_b),
    )
    job_b = ProcessingJob(
        case_id=UUID(case_b["id"]),
        asset_id=UUID(asset_b["id"]),
        sampling_fps=0.5,
        max_frames=5,
    )
    req_session.add(job_b)
    req_session.commit()
    req_session.refresh(job_b)
    run_processing_job(job_b.id, lambda: Session(bind), provider=provider_b)

    # 1. Verify official google-genai Part.from_bytes sent real JPEG + WAV bytes
    mime_types_sent = {c["mime_type"] for c in models_a.calls}
    assert "image/jpeg" in mime_types_sent
    assert "audio/wav" in mime_types_sent
    assert all(c["byte_len"] > 0 for c in models_a.calls)

    # 2. Verify job A completed with real transcript_status="transcribed" and AI observations
    job_a_read = client.get(f"/api/cases/{case_a['id']}/jobs/{job_a.id}").json()
    assert job_a_read["status"] == "completed"
    assert job_a_read["ai_inference_status"] == "completed"
    assert job_a_read["transcript_status"] == "transcribed"

    # 3. Verify natural-language query retrieves the exact 4000ms model observation!
    nl_res = client.post(
        f"/api/cases/{case_a['id']}/memory/search",
        json={
            "query": "show the moment the robotic instrument approaches the surgical phantom",
            "mode": "visual",
        },
    ).json()
    assert nl_res["status"] == "ok"
    assert len(nl_res["hits"]) >= 1
    top = nl_res["hits"][0]
    assert top["source_asset_id"] == asset_a["id"]
    assert top["start_ms"] == 4000
    assert top["end_ms"] == 6000
    # PR #30 P0: mock-provider run without a configured key is a QA fixture,
    # not live model evidence — provenance is explicit, never assumed.
    assert top["evidence_kind"] == "qa_fixture"
    assert top["model_generated"] is False
    assert top["provider"] == "gemini"
    assert "gemini" in top["model_metadata"]
    assert top["uncertainty_note"] == "Phantom educational model only; not patient tissue."
    assert top["relevance_is_not_truth"] is True

    # 4. Spoken search retrieves the 2500ms audio transcript segment
    spoken_res = client.post(
        f"/api/cases/{case_a['id']}/memory/search",
        json={"query": "needle actuator phantom", "mode": "spoken"},
    ).json()
    assert spoken_res["status"] == "ok"
    assert spoken_res["hits"][0]["start_ms"] == 2500
    assert spoken_res["hits"][0]["evidence_kind"] == "qa_fixture"
    assert spoken_res["hits"][0]["model_generated"] is False

    # 5. Irrelevant query returns truthful no_evidence_found
    irrel = client.post(
        f"/api/cases/{case_a['id']}/memory/search",
        json={"query": "cardiac bypass graft occlusion", "mode": "multimodal"},
    ).json()
    assert irrel["status"] == "no_evidence_found"
    assert irrel["hits"] == []

    # 6. Strict cross-case isolation: Case B never sees Case A's robotic phantom observations
    iso = client.post(
        f"/api/cases/{case_b['id']}/memory/search",
        json={"query": "show the moment the robotic instrument approaches the surgical phantom", "mode": "multimodal"},
    ).json()
    assert iso["status"] == "no_evidence_found"
    assert iso["hits"] == []

    # Case B finds its OWN distinct content at 6000ms
    thor_hit = client.post(
        f"/api/cases/{case_b['id']}/memory/search",
        json={"query": "endoscopic stapler inspection", "mode": "visual"},
    ).json()
    assert thor_hit["status"] == "ok"
    assert thor_hit["hits"][0]["start_ms"] == 6000
    assert thor_hit["hits"][0]["source_asset_id"] == asset_b["id"]

    try:
        next(session_gen)
    except StopIteration:
        pass


def test_gemini_unconfigured_without_api_key_never_fabricates_observations(client, monkeypatch):
    """Without GEMINI_API_KEY, the real provider returns not_configured with zero AI observations."""
    from app.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    try:
        case = _create_case(client, "No Key Honest Case")
        asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
        job = client.post(
            f"/api/cases/{case['id']}/assets/{asset['id']}/process",
            json={"sampling_fps": 0.5, "max_frames": 6},
        ).json()
        done = client.get(f"/api/cases/{case['id']}/jobs/{job['id']}").json()
        assert done["ai_inference_status"] == "not_configured"
        ai_obs = client.get(
            f"/api/cases/{case['id']}/assets/{asset['id']}/observations",
            params={"modality": "ai_observation"},
        ).json()
        assert ai_obs == []
    finally:
        get_settings.cache_clear()


def test_gemini_outage_fails_gracefully_with_zero_fabricated_findings(client):
    """When all Gemini API calls fail/timeout, ai_inference_status is 'failed' and 0 AI obs persist."""
    case = _create_case(client, "Outage Resilience Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_thoracic())

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    class _AlwaysDownModels:
        def generate_content(self, **_kwargs):
            raise RuntimeError("503 Service Unavailable: upstream Gemini outage")

    provider = GeminiMultimodalProvider(
        max_frames_per_job=3,
        max_retries=1,
        retry_backoff_seconds=0.0,
        client_factory=lambda _key: SimpleNamespace(models=_AlwaysDownModels()),
    )

    job = ProcessingJob(
        case_id=UUID(case["id"]),
        asset_id=UUID(asset["id"]),
        sampling_fps=0.5,
        max_frames=3,
    )
    req_session.add(job)
    req_session.commit()
    req_session.refresh(job)
    run_processing_job(job.id, lambda: Session(bind), provider=provider)

    done = client.get(f"/api/cases/{case['id']}/jobs/{job.id}").json()
    assert done["status"] == "completed"  # FFmpeg preprocessing succeeded
    assert done["ai_inference_status"] == "failed"  # AI outage reported truthfully
    assert "503" in (done["ai_inference_message"] or "")
    ai_obs = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/observations",
        params={"modality": "ai_observation"},
    ).json()
    assert ai_obs == []

    try:
        next(session_gen)
    except StopIteration:
        pass
