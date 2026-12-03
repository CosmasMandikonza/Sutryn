from __future__ import annotations

"""
Tests for multimodal media processing (Issue #6 / SUT-05) and Issue #7 memory contract.

Uses real FFmpeg-generated MP4 fixtures:
  - sutryn_sim_A_8s.mp4 (8s, 1280x720, H.264 + AAC)
  - sutryn_sim_B_15s.mp4 (15s, 854x480, H.264 + AAC)
  - sutryn_sim_C_noaudio_5s.mp4 (5s, 640x360, H.264, no audio)
  - fake MP4 bytes (corrupt / failed validation)
"""

import io
from datetime import datetime, timezone
from uuid import uuid4

from app.services.memory_engine import UnconfiguredMemoryEngine
from app.services.media_processor import compute_sample_timestamps_ms
from app.services.providers import FrameEnvelope, FrameFanoutDispatcher
from tests.conftest import (
    make_fake_mp4_bytes,
    read_video_a,
    read_video_b,
    read_video_c_noaudio,
)


def _create_case(client, title="Processing Case"):
    return client.post("/api/cases", json={"title": title}).json()


def _upload(client, case_id: str, filename: str, data: bytes):
    return client.post(
        f"/api/cases/{case_id}/assets",
        files={"file": (filename, io.BytesIO(data), "video/mp4")},
    ).json()["asset"]


# ---------------------------------------------------------------------------
# Two different recordings -> independent timestamps, real JPEG/WAV artifacts,
# honest AI-unconfigured status
# ---------------------------------------------------------------------------


def test_process_two_different_recordings_timestamps_and_artifacts(client):
    case_a = _create_case(client, "Sim A Case")
    case_b = _create_case(client, "Sim B Case")

    asset_a = _upload(client, case_a["id"], "sutryn_sim_A_8s.mp4", read_video_a())
    asset_b = _upload(client, case_b["id"], "sutryn_sim_B_15s.mp4", read_video_b())

    # Process Video A (8s @ 0.5 fps -> timestamps [0, 2000, 4000, 6000])
    resp_a = client.post(
        f"/api/cases/{case_a['id']}/assets/{asset_a['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 30},
    )
    assert resp_a.status_code == 202
    job_a_id = resp_a.json()["id"]

    job_a = client.get(f"/api/cases/{case_a['id']}/jobs/{job_a_id}").json()
    assert job_a["status"] == "completed"
    assert job_a["progress_percent"] == 100
    assert job_a["frames_extracted"] == 4
    assert job_a["has_audio"] is True
    assert job_a["audio_extracted"] is True
    assert job_a["audio_url"] is not None
    assert job_a["transcript_status"] == "audio_extracted_no_stt_provider"
    # Truthfulness: without GEMINI_API_KEY, AI inference must report not_configured
    assert job_a["ai_inference_status"] == "not_configured"
    assert "GEMINI_API_KEY" in (job_a["ai_inference_message"] or "")

    # Verify asset analysis_status reflects preprocessing without AI
    asset_a_after = client.get(f"/api/cases/{case_a['id']}/assets/{asset_a['id']}").json()
    assert asset_a_after["media_status"] == "validated"
    assert asset_a_after["analysis_status"] == "preprocessed_no_ai"

    # Verify extracted frame observations + real JPEG serving over /media/derived/...
    obs_a_frames = client.get(
        f"/api/cases/{case_a['id']}/assets/{asset_a['id']}/observations",
        params={"modality": "video_frame"},
    ).json()
    assert [o["source_media_time_ms"] for o in obs_a_frames] == [0, 2000, 4000, 6000]
    for o in obs_a_frames:
        assert o["case_id"] == case_a["id"]
        assert o["asset_id"] == asset_a["id"]
        assert o["provider"] == "ffmpeg_preprocessor"
        assert o["received_at"] is not None
        assert o["artifact_url"].startswith("/media/derived/")
        img_resp = client.get(o["artifact_url"])
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"] == "image/jpeg"
        assert img_resp.content[:2] == b"\xff\xd8"  # real JPEG SOI marker

    # Verify extracted WAV audio artifact is servable
    wav_resp = client.get(job_a["audio_url"])
    assert wav_resp.status_code == 200
    assert wav_resp.content[:4] == b"RIFF"

    # Process Video B (15s @ 0.5 fps -> timestamps [0, 2000, ..., 14000] = 8 frames)
    resp_b = client.post(
        f"/api/cases/{case_b['id']}/assets/{asset_b['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 30},
    )
    assert resp_b.status_code == 202
    job_b = client.get(f"/api/cases/{case_b['id']}/jobs/{resp_b.json()['id']}").json()
    assert job_b["status"] == "completed"
    assert job_b["frames_extracted"] == 8

    obs_b_frames = client.get(
        f"/api/cases/{case_b['id']}/assets/{asset_b['id']}/observations",
        params={"modality": "video_frame"},
    ).json()
    assert [o["source_media_time_ms"] for o in obs_b_frames] == [
        0, 2000, 4000, 6000, 8000, 10000, 12000, 14000
    ]


# ---------------------------------------------------------------------------
# Missing audio -> truthful no_audio state, zero invented transcripts
# ---------------------------------------------------------------------------


def test_process_video_without_audio_records_honest_no_audio_state(client):
    case = _create_case(client, "No Audio Case")
    asset = _upload(client, case["id"], "sutryn_sim_C_noaudio_5s.mp4", read_video_c_noaudio())

    resp = client.post(
        f"/api/cases/{case['id']}/assets/{asset['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 20},
    )
    assert resp.status_code == 202
    job = client.get(f"/api/cases/{case['id']}/jobs/{resp.json()['id']}").json()
    assert job["status"] == "completed"
    assert job["frames_extracted"] == 3  # 0ms, 2000ms, 4000ms for 5s clip
    assert job["has_audio"] is False
    assert job["audio_extracted"] is False
    assert job["audio_url"] is None
    assert job["transcript_status"] == "no_audio"

    audio_obs = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/observations",
        params={"modality": "audio_track"},
    ).json()
    assert len(audio_obs) == 1
    assert "no audio stream" in audio_obs[0]["summary"].lower()
    assert audio_obs[0]["artifact_url"] is None


# ---------------------------------------------------------------------------
# Corrupt / failed-validation asset -> truthful unsupported job state
# ---------------------------------------------------------------------------


def test_process_corrupt_asset_returns_unsupported_job(client):
    case = _create_case(client, "Corrupt Media Case")
    asset = _upload(client, case["id"], "broken.mp4", make_fake_mp4_bytes(1024))
    assert asset["status"] == "failed"

    resp = client.post(f"/api/cases/{case['id']}/assets/{asset['id']}/process")
    assert resp.status_code == 202
    job = resp.json()
    assert job["status"] == "unsupported"
    assert job["current_step"] == "unsupported"
    assert job["progress_percent"] == 0
    assert job["frames_extracted"] == 0
    assert job["ai_inference_status"] == "skipped"
    assert job["error_message"] is not None

    # No fabricated observations
    obs = client.get(f"/api/cases/{case['id']}/assets/{asset['id']}/observations").json()
    assert obs == []


# ---------------------------------------------------------------------------
# Case isolation across jobs & observations
# ---------------------------------------------------------------------------


def test_processing_case_isolation(client):
    case_a = _create_case(client, "Isolated A")
    case_b = _create_case(client, "Isolated B")
    asset_a = _upload(client, case_a["id"], "a.mp4", read_video_a())
    asset_b = _upload(client, case_b["id"], "b.mp4", read_video_c_noaudio())

    job_a = client.post(
        f"/api/cases/{case_a['id']}/assets/{asset_a['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 10},
    ).json()
    client.post(
        f"/api/cases/{case_b['id']}/assets/{asset_b['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 10},
    )

    # Cross-case job lookup must 404
    assert client.get(f"/api/cases/{case_b['id']}/jobs/{job_a['id']}").status_code == 404
    # Cross-case observation lookup must 404
    assert client.get(f"/api/cases/{case_b['id']}/assets/{asset_a['id']}/observations").status_code == 404

    # Case B observations must never contain Case A IDs
    case_b_obs = client.get(f"/api/cases/{case_b['id']}/observations").json()
    assert len(case_b_obs) > 0
    assert all(o["case_id"] == case_b["id"] for o in case_b_obs)
    assert all(o["asset_id"] == asset_b["id"] for o in case_b_obs)


# ---------------------------------------------------------------------------
# Idempotency, retry (force_reprocess), sampling clock invariance & frame cap
# ---------------------------------------------------------------------------


def test_idempotent_reprocess_retry_and_frame_cap(client):
    case = _create_case(client, "Idempotency & Cap")
    asset = _upload(client, case["id"], "sim_b.mp4", read_video_b())

    # First run with max_frames=3 cost safeguard
    j1 = client.post(
        f"/api/cases/{case['id']}/assets/{asset['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 3},
    ).json()
    j1_done = client.get(f"/api/cases/{case['id']}/jobs/{j1['id']}").json()
    assert j1_done["frames_extracted"] == 3

    # Second identical call without force_reprocess returns the same job (no duplicate work)
    j2 = client.post(
        f"/api/cases/{case['id']}/assets/{asset['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 3},
    ).json()
    assert j2["id"] == j1["id"]

    # Force reprocess at 1.0 fps creates a new attempt with finer timestamps still within source duration
    j3 = client.post(
        f"/api/cases/{case['id']}/assets/{asset['id']}/process",
        json={"sampling_fps": 1.0, "max_frames": 5, "force_reprocess": True},
    ).json()
    assert j3["id"] != j1["id"]
    assert j3["attempt_count"] == 2
    obs_j3 = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/observations",
        params={"modality": "video_frame"},
    ).json()
    assert [o["source_media_time_ms"] for o in obs_j3] == [0, 1000, 2000, 3000, 4000]


# ---------------------------------------------------------------------------
# Single-producer fanout deduplication (ORION duplicate-frame fix)
# ---------------------------------------------------------------------------


def test_frame_fanout_dispatches_once_per_sink_per_tick():
    case_id = uuid4()
    asset_id = uuid4()
    job_id = uuid4()
    now = datetime.now(timezone.utc)

    inference_received: list[int] = []
    memory_received: list[int] = []

    dispatcher = FrameFanoutDispatcher()
    dispatcher.register_sink("inference_sink", lambda f: inference_received.append(f.source_media_time_ms))
    dispatcher.register_sink("memory_index_sink", lambda f: memory_received.append(f.source_media_time_ms))

    env_t0 = FrameEnvelope(
        case_id=case_id,
        asset_id=asset_id,
        job_id=job_id,
        frame_index=0,
        source_media_time_ms=2000,
        end_media_time_ms=4000,
        received_at=now,
        artifact_relative_path="derived/frame_0000.jpg",
        width=1280,
        height=720,
    )
    # Emit the exact same tick twice (simulating ORION's image_frame + capture_frame bug)
    first = dispatcher.emit(env_t0)
    second = dispatcher.emit(env_t0)

    assert first == {"inference_sink": True, "memory_index_sink": True}
    assert second == {"inference_sink": False, "memory_index_sink": False}
    assert inference_received == [2000]
    assert memory_received == [2000]
    assert dispatcher.stats()["inference_sink"] == {"delivered": 1, "dedup_skipped": 1}
    assert dispatcher.stats()["memory_index_sink"] == {"delivered": 1, "dedup_skipped": 1}


def test_compute_sample_timestamps_invariance():
    assert compute_sample_timestamps_ms(8.0, 0.5, 60) == [0, 2000, 4000, 6000]
    assert compute_sample_timestamps_ms(8.0, 1.0, 60) == [0, 1000, 2000, 3000, 4000, 5000, 6000, 7000]
    assert compute_sample_timestamps_ms(15.0, 0.5, 4) == [0, 2000, 4000, 6000]
    assert compute_sample_timestamps_ms(0.0, 0.5, 10) == []


def test_unconfigured_memory_engine_contract_returns_truthful_state():
    engine = UnconfiguredMemoryEngine()
    cid = uuid4()
    st = engine.status(cid)
    assert st.state == "not_configured"
    assert st.case_id == cid
    res = engine.search(cid, "clipping cystic artery")
    assert res.status == "not_configured"
    assert res.hits == []


def test_royal_society_educational_clip_head_range_and_scene_markers(client):
    """Regression test for royal_society_microrobot_sim_16s.mp4: HEAD 200, Range 206, 2.08s & 12.40s cuts."""
    from tests.conftest import TEST_DATA_DIR
    import pytest

    clip = TEST_DATA_DIR / "royal_society_microrobot_sim_16s.mp4"
    if not clip.exists():
        pytest.skip("Royal Society educational excerpt not present")

    case = _create_case(client, "Royal Society Regression")
    asset = _upload(client, case["id"], "royal_society_microrobot_sim_16s.mp4", clip.read_bytes())
    assert asset["media_status"] == "validated"
    assert 15.5 <= asset["duration_seconds"] <= 16.5

    # Verify HEAD and byte-range 206 streaming
    head = client.head(asset["stream_url"])
    assert head.status_code == 200
    assert head.headers.get("accept-ranges", "").lower() == "bytes"
    rng = client.get(asset["stream_url"], headers={"Range": "bytes=0-65535"})
    assert rng.status_code == 206
    assert rng.headers["content-type"] == "video/mp4"

    # Process and verify real scene-transition timestamps (2.08s and 12.40s)
    job = client.post(
        f"/api/cases/{case['id']}/assets/{asset['id']}/process",
        json={"sampling_fps": 0.5, "max_frames": 20},
    ).json()
    done = client.get(f"/api/cases/{case['id']}/jobs/{job['id']}").json()
    assert done["status"] == "completed"
    scenes = client.get(
        f"/api/cases/{case['id']}/assets/{asset['id']}/observations",
        params={"modality": "scene_event"},
    ).json()
    times = [s["source_media_time_ms"] for s in scenes]
    assert any(1900 <= t <= 2300 for t in times), f"Expected ~2080ms cut, got {times}"
    assert any(12200 <= t <= 12600 for t in times), f"Expected ~12400ms cut, got {times}"
