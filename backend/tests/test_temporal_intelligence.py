from __future__ import annotations

"""
Workstream A tests — Issue #8 temporal multimodal intelligence (contract §3).

TRUTHFULNESS BOUNDARY: provider interactions use an injected mock client factory
(mocked-SDK contract tests) — they are NOT proof of live Gemini API calls.
"""

import io
import json
from types import SimpleNamespace
from uuid import UUID

from sqlmodel import Session

from app.models import ProcessingJob, TemporalObservation
from app.services.context_pipeline import (
    derive_context_states,
    retry_failed_windows,
    run_temporal_pipeline,
)
from app.services.providers import GeminiMultimodalProvider
from app.services.procedure_profiles import get_profile
from app.services.temporal import plan_windows, validate_window_params
from tests.conftest import read_video_proc_laparoscopic, read_video_proc_thoracic


def _create_case(client, title: str):
    return client.post("/api/cases", json={"title": title}).json()


def _upload(client, case_id: str, filename: str, data: bytes):
    return client.post(
        f"/api/cases/{case_id}/assets",
        files={"file": (filename, io.BytesIO(data), "video/mp4")},
    ).json()["asset"]


class _MockWindowModels:
    """Mocked google-genai models verifying real inline video Part payloads per window."""

    def __init__(self, responses_by_call: list[str | Exception]):
        self.responses_by_call = responses_by_call
        self.calls: list[dict] = []
        self._call_idx = 0

    def generate_content(self, *, model: str, contents: list, config=None):
        part = contents[0]
        mime = getattr(getattr(part, "inline_data", None), "mime_type", None)
        data = getattr(getattr(part, "inline_data", None), "data", b"")
        self.calls.append({"model": model, "mime_type": mime, "bytes": len(data or b"")})
        idx = self._call_idx
        self._call_idx += 1
        response = self.responses_by_call[idx]
        if isinstance(response, Exception):
            raise response
        return SimpleNamespace(text=response)


def _window_response(observations: list[dict]) -> str:
    return json.dumps({"observations": observations})


# ---------------------------------------------------------------------------
# 1. Window planner: complete coverage, overlap, bounds, explicit partial cap
# ---------------------------------------------------------------------------


def test_window_planner_complete_coverage_bounds_and_overlap():
    from uuid import uuid4

    asset_id, job_id = uuid4(), uuid4()
    plan = plan_windows(16000, asset_id, job_id, "sha256:test", window_ms=8000, overlap_ms=2000)
    spans = [(w.start_ms, w.end_ms) for w in plan.windows]
    assert spans == [(0, 8000), (6000, 14000), (12000, 16000)]
    assert plan.coverage_status == "complete"
    assert plan.windows[0].ordinal == 0
    # Every window bounded within [0, duration]
    assert all(0 <= w.start_ms < w.end_ms <= 16000 for w in plan.windows)

    # Validate request param bounds
    w, o, f = validate_window_params(16000, window_ms=999999, overlap_ms=999999, sample_fps=999)
    assert 4000 <= w <= 20000 and o <= w // 2 and 0.5 <= f <= 4.0

    # Explicit partial coverage when cap forces stride extension
    tiny = plan_windows(600000, asset_id, job_id, "sha256:test", window_ms=8000, overlap_ms=2000)
    assert tiny.coverage_status == "partial"
    assert tiny.truncation_note != ""
    assert len(tiny.windows) <= 60
    assert tiny.windows[-1].end_ms <= 600000


# ---------------------------------------------------------------------------
# 2. Full temporal pipeline: observations, NL-free context at playhead, timeline
# ---------------------------------------------------------------------------


def test_temporal_pipeline_observations_context_and_historical_playhead(client):
    case = _create_case(client, "Temporal Case A")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())

    assert asset["source_sha256"] and len(asset["source_sha256"]) == 64

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    # 12s clip @ 8s/2s overlap -> windows [0-8000, 6000-12000]
    responses = [
        _window_response(
            [
                {
                    "relative_start_ms": 0,
                    "relative_end_ms": 3000,
                    "description": "Synthetic training slate visible with text overlay.",
                    "visible_instruments": [],
                    "visible_actions": [],
                    "visibility": "visible",
                    "uncertainty_note": "Test content label, not clinical finding.",
                    "activity_candidate": "object_manipulation",
                }
            ]
        ),
        _window_response(
            [
                {
                    "relative_start_ms": 1000,
                    "relative_end_ms": 5000,
                    "description": "Dark slate with closure-check text overlay.",
                    "visible_instruments": [],
                    "visible_actions": [],
                    "visibility": "visible",
                    "uncertainty_note": "Test content label, not clinical finding.",
                    "activity_candidate": "instrument_handling",
                }
            ]
        ),
    ]
    window_models = _MockWindowModels(responses)  # ONE instance across all window calls
    provider = GeminiMultimodalProvider(
        max_retries=1,
        retry_backoff_seconds=0.0,
        client_factory=lambda _k: SimpleNamespace(models=window_models),
    )

    job = ProcessingJob(
        case_id=UUID(case["id"]),
        asset_id=UUID(asset["id"]),
        mode="temporal",
        profile_id="generic_simulation",
        sampling_fps=0.5,
        max_frames=10,
    )
    req_session.add(job)
    req_session.commit()
    req_session.refresh(job)
    run_temporal_pipeline(job.id, lambda: Session(bind), provider=provider)

    done = client.get(f"/api/cases/{case['id']}/jobs/{job.id}").json()
    assert done["status"] == "completed"
    assert done["mode"] == "temporal"
    assert done["windows_total"] == 2
    assert done["windows_completed"] == 2
    assert done["windows_failed"] == 0
    assert done["coverage_status"] == "complete"

    timeline_full = client.get(f"/api/cases/{case['id']}/assets/{asset['id']}/context/timeline").json()
    assert timeline_full["windows"][0]["status"] in ("completed", "completed_empty")
    assert timeline_full["windows"][1]["status"] in ("completed", "completed_empty")

    # Contract §3: absolute timestamps computed SERVER-SIDE.
    timeline = client.get(f"/api/cases/{case['id']}/assets/{asset['id']}/context/timeline").json()
    assert timeline["coverage_status"] == "complete"
    assert len(timeline["observations"]) == 2
    # Window 2 relative [1000, 5000] -> absolute [7000, 11000]
    if not any(o["start_ms"] == 7000 for o in timeline["observations"]):
        print(
            "DBG OBS:",
            [(o["start_ms"], o["end_ms"], o["description"][:40]) for o in timeline["observations"]],
        )
        print(
            "DBG WINDOWS:",
            [(w["ordinal"], w["status"], (w["error_message"] or "")[:150]) for w in timeline["windows"]],
        )
    obs_7000 = next(o for o in timeline["observations"] if o["start_ms"] == 7000)
    assert obs_7000["end_ms"] == 11000
    assert obs_7000["provider"] == "gemini"
    assert obs_7000["visibility"] == "visible"

    # State intervals: window1 obs single -> uncertain (below min_supporting=2);
    # window2 obs single -> uncertain.
    assert all(s["confidence"] in ("derived", "uncertain", "reviewer_correction") for s in timeline["states"])
    activities = {s["activity"] for s in timeline["states"]}
    assert activities <= {"object_manipulation", "instrument_handling", "uncertain"}

    # Historical playhead: at_ms=2000 -> first observation only (no future evidence)
    ctx_2000 = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/context",
        params={"at_ms": 2000},
    ).json()
    assert ctx_2000["derived_from"] == "historical_observations_only"
    assert ctx_2000["interval_start_ms"] == 0
    assert ctx_2000["interval_end_ms"] == 3000
    assert ctx_2000["activity"] in ("object_manipulation", "uncertain")

    # at_ms before any observation -> honest unknown
    ctx_0 = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/context",
        params={"at_ms": 0},
    ).json()
    # First observation starts at 0 so state should exist
    assert ctx_0["activity"] in ("object_manipulation", "uncertain", "unknown")

    # at_ms inside the last interval -> last interval covers it
    ctx_10500 = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/context",
        params={"at_ms": 10500},
    ).json()
    assert ctx_10500["interval_start_ms"] == 7000
    assert ctx_10500["interval_end_ms"] == 11000

    # Review corr. 3: at_ms in an UNOBSERVED gap (past interval end) -> honest
    # unknown, prior state NOT carried indefinitely.
    ctx_11500 = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/context",
        params={"at_ms": 11500},
    ).json()
    assert ctx_11500["activity"] == "unknown"
    assert ctx_11500["interval_start_ms"] is None

    try:
        next(session_gen)
    except StopIteration:
        pass


# ---------------------------------------------------------------------------
# 3. Validation honesty: malformed JSON fails window; invalid offsets rejected
# ---------------------------------------------------------------------------


def test_temporal_malformed_json_and_invalid_offsets_rejected(client):
    case = _create_case(client, "Validation Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_thoracic())

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    # 10s clip -> windows [0-8000, 6000-10000]
    responses = [
        "this is not valid json at all {{{",  # window 0: malformed -> failed
        _window_response(
            [
                {
                    "relative_start_ms": 500,
                    "relative_end_ms": 2500,
                    "description": "Valid bright transition observation.",
                    "visible_instruments": [],
                    "visible_actions": [],
                    "visibility": "visible",
                    "uncertainty_note": "Test.",
                    "activity_candidate": "needle_handling",
                },
                {
                    "relative_start_ms": 9000,  # exceeds 4000ms window duration -> rejected
                    "relative_end_ms": 9500,
                    "description": "Out of bounds observation must be rejected.",
                    "visibility": "visible",
                    "uncertainty_note": "",
                    "activity_candidate": None,
                },
                {
                    "relative_start_ms": 200,
                    "relative_end_ms": 100,  # end <= start -> rejected
                    "description": "Inverted interval must be rejected.",
                    "visibility": "visible",
                    "uncertainty_note": "",
                    "activity_candidate": None,
                },
                {
                    "relative_start_ms": 300,
                    "relative_end_ms": 800,
                    "description": "Second valid observation for support counting.",
                    "visibility": "visible",
                    "uncertainty_note": "",
                    "activity_candidate": "needle_handling",
                },
            ]
        ),
    ]
    window_models = _MockWindowModels(responses)  # ONE instance across all window calls
    provider = GeminiMultimodalProvider(
        max_retries=0,
        retry_backoff_seconds=0.0,
        client_factory=lambda _k: SimpleNamespace(models=window_models),
    )

    job = ProcessingJob(
        case_id=UUID(case["id"]),
        asset_id=UUID(asset["id"]),
        mode="temporal",
        profile_id="suture_and_knot",
        sampling_fps=0.5,
        max_frames=10,
    )
    req_session.add(job)
    req_session.commit()
    req_session.refresh(job)
    run_temporal_pipeline(job.id, lambda: Session(bind), provider=provider)

    done = client.get(f"/api/cases/{case['id']}/jobs/{job.id}").json()
    assert done["status"] == "partial"
    assert done["windows_completed"] == 1
    assert done["windows_failed"] == 1

    timeline = client.get(f"/api/cases/{case['id']}/assets/{asset['id']}/context/timeline").json()
    assert timeline["coverage_status"] == "complete"  # windows planned cover full duration
    assert timeline["job_status"] == "partial"

    # Only the 2 schema-valid in-bounds observations persisted; out-of-bounds and
    # inverted-interval rows were rejected and NOT indexed.
    assert len(timeline["observations"]) == 2
    descriptions = [o["description"] for o in timeline["observations"]]
    assert "Out of bounds observation must be rejected." not in descriptions
    assert "Inverted interval must be rejected." not in descriptions

    # Window 0 failure is visible with its reason
    failed_windows = [w for w in timeline["windows"] if w["status"] == "failed"]
    assert len(failed_windows) == 1
    assert "Malformed JSON rejected" in failed_windows[0]["error_message"]

    # Two supporting observations of same activity -> derived state (not uncertain)
    needle_states = [s for s in timeline["states"] if s["activity"] == "needle_handling"]
    assert len(needle_states) == 1
    assert needle_states[0]["supporting_count"] == 2

    try:
        next(session_gen)
    except StopIteration:
        pass


# ---------------------------------------------------------------------------
# 4. Retry only failed windows (completed windows never re-sent)
# ---------------------------------------------------------------------------


def test_retry_only_failed_windows_idempotent_completed_untouched(client):
    case = _create_case(client, "Retry Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    responses: list = [
        "MALFORMED {{{",  # window 0 fails first time
        _window_response(
            [
                {
                    "relative_start_ms": 0,
                    "relative_end_ms": 2000,
                    "description": "Second window observation retained.",
                    "visibility": "visible",
                    "uncertainty_note": "",
                    "activity_candidate": None,
                }
            ]
        ),
    ]
    models = _MockWindowModels(responses)
    provider = GeminiMultimodalProvider(
        max_retries=0,
        retry_backoff_seconds=0.0,
        client_factory=lambda _k: SimpleNamespace(models=models),
    )

    job = ProcessingJob(
        case_id=UUID(case["id"]),
        asset_id=UUID(asset["id"]),
        mode="temporal",
        sampling_fps=0.5,
        max_frames=10,
    )
    req_session.add(job)
    req_session.commit()
    req_session.refresh(job)
    run_temporal_pipeline(job.id, lambda: Session(bind), provider=provider)

    after_first = client.get(f"/api/cases/{case['id']}/jobs/{job.id}").json()
    assert after_first["status"] == "partial"
    calls_after_first = len(models.calls)
    assert calls_after_first == 2

    # Retry: window 0 now succeeds
    models.responses_by_call.append(
        _window_response(
            [
                {
                    "relative_start_ms": 1000,
                    "relative_end_ms": 4000,
                    "description": "Recovered first window observation after retry.",
                    "visibility": "visible",
                    "uncertainty_note": "",
                    "activity_candidate": None,
                }
            ]
        )
    )
    retried = retry_failed_windows(job.id, lambda: Session(bind), provider=provider)
    assert retried == 1

    # Only ONE new provider call (the failed window); completed window NOT re-sent
    assert len(models.calls) == calls_after_first + 1

    after_retry = client.get(f"/api/cases/{case['id']}/jobs/{job.id}").json()
    assert after_retry["status"] == "completed"
    assert after_retry["windows_completed"] == 2
    assert after_retry["windows_failed"] == 0

    # Observations not duplicated (old window-0 obs replaced)
    timeline = client.get(f"/api/cases/{case['id']}/assets/{asset['id']}/context/timeline").json()
    assert len(timeline["observations"]) == 2
    descriptions = [o["description"] for o in timeline["observations"]]
    assert "Recovered first window observation after retry." in descriptions

    try:
        next(session_gen)
    except StopIteration:
        pass


# ---------------------------------------------------------------------------
# 5. Corrections: append-only, stale revision 409, profile activity validation
# ---------------------------------------------------------------------------


def test_corrections_append_only_stale_revision_and_activity_validation(client):
    case = _create_case(client, "Corrections Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())

    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

    responses = [
        _window_response(
            [
                {
                    "relative_start_ms": 0,
                    "relative_end_ms": 4000,
                    "description": "Observed activity candidate on first window.",
                    "visibility": "visible",
                    "uncertainty_note": "",
                    "activity_candidate": "object_manipulation",
                },
                {
                    "relative_start_ms": 4000,
                    "relative_end_ms": 8000,
                    "description": "Second observation same activity.",
                    "visibility": "visible",
                    "uncertainty_note": "",
                    "activity_candidate": "object_manipulation",
                },
            ]
        ),
        _window_response([]),
    ]
    window_models = _MockWindowModels(responses)  # ONE instance across all window calls
    provider = GeminiMultimodalProvider(
        max_retries=0,
        retry_backoff_seconds=0.0,
        client_factory=lambda _k: SimpleNamespace(models=window_models),
    )
    job = ProcessingJob(
        case_id=UUID(case["id"]),
        asset_id=UUID(asset["id"]),
        mode="temporal",
        profile_id="peg_transfer",
        sampling_fps=0.5,
        max_frames=10,
    )
    req_session.add(job)
    req_session.commit()
    req_session.refresh(job)
    run_temporal_pipeline(job.id, lambda: Session(bind), provider=provider)

    url = f"/api/cases/{case['id']}/assets/{asset['id']}/context/corrections"

    # Activity outside profile allowed set -> 422
    bad_activity = client.post(
        url,
        json={
            "start_ms": 0,
            "end_ms": 2000,
            "corrected_activity": "suturing_completed",
            "reason": "test invalid activity",
            "expected_revision": 0,
        },
    )
    assert bad_activity.status_code == 422

    # Stale expected_revision -> 409
    stale = client.post(
        url,
        json={
            "start_ms": 0,
            "end_ms": 2000,
            "corrected_activity": "object_transport",
            "reason": "reviewer sees transport",
            "expected_revision": 5,
        },
    )
    assert stale.status_code == 409

    # Valid correction (revision 0 -> 1)
    ok = client.post(
        url,
        json={
            "start_ms": 0,
            "end_ms": 2000,
            "corrected_activity": "object_transport",
            "reason": "Reviewer confirms transport in this span.",
            "expected_revision": 0,
        },
    )
    assert ok.status_code == 201
    assert ok.json()["revision"] == 1

    # Stale after first correction (expected_revision 0 now stale) -> 409
    stale2 = client.post(
        url,
        json={
            "start_ms": 2000,
            "end_ms": 4000,
            "corrected_activity": "object_release",
            "reason": "second review",
            "expected_revision": 0,
        },
    )
    assert stale2.status_code == 409

    # Second valid correction (expected_revision 1 -> 2)
    ok2 = client.post(
        url,
        json={
            "start_ms": 2000,
            "end_ms": 4000,
            "corrected_activity": "object_release",
            "reason": "Reviewer confirms release in this span.",
            "expected_revision": 1,
        },
    )
    assert ok2.status_code == 201
    assert ok2.json()["revision"] == 2

    # Append-only listing preserves both events in order
    listing = client.get(url).json()
    assert [c["revision"] for c in listing] == [1, 2]

    # Context at corrected interval reflects correction with reviewer reason
    ctx = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/context",
        params={"at_ms": 1000},
    ).json()
    assert ctx["activity"] == "object_transport"
    assert ctx["confidence"] == "reviewer_correction"
    assert "Reviewer confirms transport" in ctx["reason"]

    try:
        next(session_gen)
    except StopIteration:
        pass


# ---------------------------------------------------------------------------
# 6. Cross-case isolation for context endpoints
# ---------------------------------------------------------------------------


def test_context_endpoints_cross_case_isolation(client):
    case_a = _create_case(client, "Context A")
    case_b = _create_case(client, "Context B")
    asset_a = _upload(client, case_a["id"], "a.mp4", read_video_proc_laparoscopic())

    # Case B context lookup for case A asset -> 404
    r1 = client.get(
        f"/api/cases/{case_b['id']}/assets/{asset_a['id']}/context",
        params={"at_ms": 1000},
    )
    assert r1.status_code == 404
    r2 = client.get(f"/api/cases/{case_b['id']}/assets/{asset_a['id']}/context/timeline")
    assert r2.status_code == 404
    r3 = client.post(
        f"/api/cases/{case_b['id']}/assets/{asset_a['id']}/context/corrections",
        json={
            "start_ms": 0,
            "end_ms": 1000,
            "corrected_activity": "object_manipulation",
            "reason": "x",
            "expected_revision": 0,
        },
    )
    assert r3.status_code == 404


# ---------------------------------------------------------------------------
# 7. Reducer unit: min_supporting, historical playhead, corrections precedence
# ---------------------------------------------------------------------------


def test_reducer_min_supporting_and_historical_playhead_no_future_evidence():
    observations = [
        {"id": "o1", "start_ms": 0, "end_ms": 3000, "activity_candidate": "object_manipulation", "visibility": "visible"},
        {"id": "o2", "start_ms": 3000, "end_ms": 6000, "activity_candidate": "object_manipulation", "visibility": "visible"},
        {"id": "o3", "start_ms": 6000, "end_ms": 9000, "activity_candidate": "object_transport", "visibility": "visible"},
        {"id": "o4", "start_ms": 9000, "end_ms": 12000, "activity_candidate": "object_release", "visibility": "visible"},
    ]
    profile = get_profile("peg_transfer")
    states = derive_context_states(
        observations=observations,
        corrections=[],
        profile_id=profile.id,
        profile_version=profile.version,
        min_supporting=profile.min_supporting,
    )
    manip = [s for s in states if s["activity"] == "object_manipulation"]
    assert manip and manip[0]["supporting_count"] == 2
    transport = [s for s in states if s["activity"] == "object_transport"]
    assert transport and transport[0]["confidence"] == "uncertain"  # 1 supporting < 2

    # Historical playhead at 4000ms (causal live mode): transport observation
    # (starts at 6000) excluded — no future evidence.
    historical = derive_context_states(
        observations=observations,
        corrections=[],
        profile_id=profile.id,
        profile_version=profile.version,
        min_supporting=profile.min_supporting,
        at_ms=4000,
        derivation_mode="causal",
    )
    assert all(s["start_ms"] <= 4000 for s in historical)
    assert all("object_transport" != s["activity"] or s["confidence"] == "uncertain" for s in historical)


# ---------------------------------------------------------------------------
# 8. Retrieval: negation/irrelevant queries honest; no substring false positives
# ---------------------------------------------------------------------------


def test_retrieval_negation_and_no_substring_false_positives(client):
    case = _create_case(client, "Retrieval Precision Case")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_thoracic())
    client.post(
        f"/api/cases/{case['id']}/assets/{asset['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 10},
    )

    # Irrelevant query -> honest no match
    res = client.post(
        f"/api/cases/{case['id']}/memory/search",
        json={"query": "cardiac bypass graft occlusion", "mode": "multimodal"},
    ).json()
    assert res["status"] == "no_evidence_found"
    assert res["hits"] == []

    # Substring false-positive regression: "darkness" shares a 4-char stem with
    # "dark" content, but the removed OR/substring heuristic must NOT match it.
    res_sub = client.post(
        f"/api/cases/{case['id']}/memory/search",
        json={"query": "darkness", "mode": "multimodal"},
    ).json()
    assert res_sub["status"] == "no_evidence_found"
    assert res_sub["hits"] == []


# ---------------------------------------------------------------------------
# 9. Unconfigured temporal mode stays honest
# ---------------------------------------------------------------------------


def test_temporal_unconfigured_reports_failed_windows_without_fabrication(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()
    try:
        case = _create_case(client, "Temporal Unconfigured")
        asset = _upload(client, case["id"], "clip.mp4", read_video_proc_thoracic())
        job = client.post(
            f"/api/cases/{case['id']}/assets/{asset['id']}/process",
            json={"mode": "temporal", "profile_id": "peg_transfer", "sampling_fps": 0.5, "max_frames": 6},
        )
        assert job.status_code == 202
        # Poll until the background task finishes
        job_id = job.json()["id"]
        import time

        for _ in range(40):
            done = client.get(f"/api/cases/{case['id']}/jobs/{job_id}").json()
            if done["status"] in ("completed", "partial", "failed"):
                break
            time.sleep(0.1)
        assert done["status"] in ("failed", "partial")
        assert done["ai_inference_status"] == "not_configured"
        ai_obs = client.get(
            f"/api/cases/{case['id']}/assets/{asset['id']}/observations",
            params={"modality": "ai_observation"},
        ).json()
        assert ai_obs == []
    finally:
        get_settings.cache_clear()
