from __future__ import annotations

"""
Tests for the video upload API (Issues #4 + #5) — PR #19 corrections.

Uses real FFmpeg-generated playable test videos.
Verifies correct status semantics, duration extraction, and error paths.
"""

import io
import uuid

from tests.conftest import make_fake_mp4_bytes, read_video_a, read_video_b


def _create_case(client, title="Upload Test Case"):
    return client.post("/api/cases", json={"title": title}).json()


def _upload(client, case_id: str, filename: str = "sim_a.mp4", data: bytes | None = None, mime: str = "video/mp4"):
    if data is None:
        data = read_video_a()
    return client.post(
        f"/api/cases/{case_id}/assets",
        files={"file": (filename, io.BytesIO(data), mime)},
    )


# ---------------------------------------------------------------------------
# AT-2: Real upload → status should be "ready" after FFprobe validation
# ---------------------------------------------------------------------------

def test_upload_real_video_a(client):
    """Real playable video → status=ready, media_status=validated, analysis_status=not_indexed, duration extracted."""
    case = _create_case(client)
    resp = _upload(client, case["id"], filename="sutryn_sim_A_8s.mp4", data=read_video_a())
    assert resp.status_code == 201
    body = resp.json()
    asset = body["asset"]
    assert asset["status"] == "ready", f"Expected ready, got: {asset['status']} / {asset.get('error_message')}"
    assert asset["media_status"] == "validated"
    assert asset["analysis_status"] == "not_indexed"
    # Duration should be ~8 seconds (allow ±1s tolerance)
    assert asset["duration_seconds"] is not None
    assert 7.0 <= asset["duration_seconds"] <= 9.0, f"Unexpected duration: {asset['duration_seconds']}"
    assert asset["original_filename"] == "sutryn_sim_A_8s.mp4"
    assert body["stream_url"].startswith("/media/")
    assert body["asset"]["stream_url"].startswith("/media/")


def test_upload_real_video_b(client):
    """Real playable video B (different duration) → status=ready."""
    case = _create_case(client)
    resp = _upload(client, case["id"], filename="sutryn_sim_B_15s.mp4", data=read_video_b())
    assert resp.status_code == 201
    asset = resp.json()["asset"]
    assert asset["status"] == "ready"
    # Duration should be ~15 seconds
    assert asset["duration_seconds"] is not None
    assert 14.0 <= asset["duration_seconds"] <= 16.0, f"Unexpected duration: {asset['duration_seconds']}"


# ---------------------------------------------------------------------------
# AT-5: Case isolation
# ---------------------------------------------------------------------------

def test_two_cases_asset_isolation(client):
    """Assets uploaded to case A must not appear under case B."""
    case_a = _create_case(client, "Case A")
    case_b = _create_case(client, "Case B")
    _upload(client, case_a["id"], filename="video_a.mp4", data=read_video_a())
    _upload(client, case_b["id"], filename="video_b.mp4", data=read_video_b())

    assets_a = client.get(f"/api/cases/{case_a['id']}/assets").json()
    assets_b = client.get(f"/api/cases/{case_b['id']}/assets").json()
    assert len(assets_a) == 1
    assert len(assets_b) == 1
    assert assets_a[0]["original_filename"] == "video_a.mp4"
    assert assets_b[0]["original_filename"] == "video_b.mp4"


# ---------------------------------------------------------------------------
# AT-3: Persist across requests
# ---------------------------------------------------------------------------

def test_upload_persists_across_requests(client):
    """Uploaded asset must be retrievable in a subsequent request."""
    case = _create_case(client)
    upload_resp = _upload(client, case["id"])
    asset_id = upload_resp.json()["asset"]["id"]
    get_resp = client.get(f"/api/cases/{case['id']}/assets/{asset_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == asset_id
    assert get_resp.json()["status"] == "ready"


def test_list_assets_for_case(client):
    case = _create_case(client)
    _upload(client, case["id"], filename="a.mp4", data=read_video_a())
    _upload(client, case["id"], filename="b.mp4", data=read_video_b())
    resp = client.get(f"/api/cases/{case['id']}/assets")
    assert resp.status_code == 200
    names = [a["original_filename"] for a in resp.json()]
    assert "a.mp4" in names
    assert "b.mp4" in names


# ---------------------------------------------------------------------------
# AT-4: Media stream URL accessible (200 OK + correct content-type)
# ---------------------------------------------------------------------------

def test_media_stream_url_accessible(client):
    """The stream_url returned must be accessible via GET and HEAD and serve video/mp4."""
    case = _create_case(client)
    upload_resp = _upload(client, case["id"])
    stream_url = upload_resp.json()["stream_url"]
    head_resp = client.head(stream_url)
    assert head_resp.status_code == 200
    assert head_resp.headers.get("accept-ranges", "").lower() == "bytes"
    media_resp = client.get(stream_url)
    assert media_resp.status_code == 200
    assert "video" in media_resp.headers.get("content-type", "")
    assert media_resp.headers.get("accept-ranges", "").lower() == "bytes"


def test_media_byte_range_request(client):
    """HTTP byte-range request must return 206 Partial Content with Content-Range."""
    case = _create_case(client)
    upload_resp = _upload(client, case["id"])
    stream_url = upload_resp.json()["stream_url"]
    # Request first 1024 bytes
    range_resp = client.get(stream_url, headers={"Range": "bytes=0-1023"})
    assert range_resp.status_code == 206, f"Expected 206, got {range_resp.status_code}"
    assert "content-range" in range_resp.headers, "Missing Content-Range header"
    cr = range_resp.headers["content-range"]
    assert cr.startswith("bytes 0-1023/"), f"Unexpected Content-Range: {cr}"


# ---------------------------------------------------------------------------
# AT-6: Error paths
# ---------------------------------------------------------------------------

def test_upload_to_nonexistent_case(client):
    fake_id = str(uuid.uuid4())
    resp = _upload(client, fake_id)
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "NOT_FOUND"


def test_upload_empty_file(client):
    case = _create_case(client)
    resp = client.post(
        f"/api/cases/{case['id']}/assets",
        files={"file": ("empty.mp4", io.BytesIO(b""), "video/mp4")},
    )
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "EMPTY_FILE"


def test_upload_unsupported_type(client):
    """A file that is genuinely not a supported video type must return 415."""
    case = _create_case(client)
    resp = client.post(
        f"/api/cases/{case['id']}/assets",
        files={"file": ("report.pdf", io.BytesIO(b"%PDF-1.4 corrupt content"), "application/pdf")},
    )
    assert resp.status_code == 415
    assert resp.json()["detail"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_upload_fake_mp4_header_fails_validation(client):
    """
    A file with valid MP4 magic bytes but no real video data must still be accepted
    for storage but marked as status=failed (magic bytes pass, FFprobe rejects).
    """
    case = _create_case(client)
    fake_data = make_fake_mp4_bytes(1024)
    resp = _upload(client, case["id"], filename="fake.mp4", data=fake_data)
    assert resp.status_code == 201
    asset = resp.json()["asset"]
    assert asset["status"] == "failed", f"Expected failed, got: {asset['status']}"
    assert asset["media_status"] == "failed"
    assert asset["analysis_status"] == "not_indexed"
    assert asset["error_message"] is not None
    assert asset["duration_seconds"] is None


# ---------------------------------------------------------------------------
# AT-7: No hardcoded filenames
# ---------------------------------------------------------------------------

def test_upload_renamed_file_works(client):
    """Renaming the file must not break upload — no hardcoded filenames."""
    case = _create_case(client)
    resp = _upload(client, case["id"], filename="appendectomy_sim_v2.mp4", data=read_video_a())
    assert resp.status_code == 201
    assert resp.json()["asset"]["original_filename"] == "appendectomy_sim_v2.mp4"
    assert resp.json()["asset"]["status"] == "ready"


# ---------------------------------------------------------------------------
# Delete asset
# ---------------------------------------------------------------------------

def test_delete_asset(client):
    case = _create_case(client)
    asset_id = _upload(client, case["id"]).json()["asset"]["id"]
    del_resp = client.delete(f"/api/cases/{case['id']}/assets/{asset_id}")
    assert del_resp.status_code == 204
    get_resp = client.get(f"/api/cases/{case['id']}/assets/{asset_id}")
    assert get_resp.status_code == 404


# ---------------------------------------------------------------------------
# Missing file on disk — stream URL returns 404 not a crash
# ---------------------------------------------------------------------------

def test_stream_url_for_missing_file_returns_404(client, tmp_path):
    """
    If a file is deleted from disk after upload, the /media/ endpoint
    must return 404 rather than crashing.
    """
    case = _create_case(client)
    upload_resp = _upload(client, case["id"])
    stream_url = upload_resp.json()["stream_url"]

    # Confirm it works first
    assert client.get(stream_url).status_code == 200

    # Delete the actual file from disk
    from app.config import get_settings
    settings = get_settings()
    from pathlib import Path
    # Find the file by scanning the case media directory
    media_dir = Path(settings.media_local_dir) / case["id"]
    for f in media_dir.iterdir():
        f.unlink()

    # Now the stream URL must return 404
    missing_resp = client.get(stream_url)
    assert missing_resp.status_code == 404
    assert missing_resp.json()["detail"]["code"] == "NOT_FOUND"


# ---------------------------------------------------------------------------
# Oversized upload — HTTP 413 and no partial file on disk
# ---------------------------------------------------------------------------

def test_upload_explicit_provenance_persists_without_filename_reliance(client):
    """Explicit source attribution/license metadata persists in DB and updates cleanly via PATCH."""
    case = _create_case(client, "Provenance Test Case")
    resp = client.post(
        f"/api/cases/{case['id']}/assets",
        files={"file": ("arbitrary_clip_01.mp4", io.BytesIO(read_video_a()), "video/mp4")},
        data={
            "source_attribution": "The Royal Society",
            "source_license": "CC BY 3.0",
            "source_url": "https://commons.wikimedia.org/wiki/File:Eye_surgery_with_micro-robots_-_The_Royal_Society.webm",
            "source_notes": "Ophthalmic phantom micro-robotics educational demonstration (16s edited excerpt).",
            "license_review_status": "pending_review",
        },
    )
    assert resp.status_code == 201
    asset = resp.json()["asset"]
    assert asset["source_attribution"] == "The Royal Society"
    assert asset["source_license"] == "CC BY 3.0"
    assert asset["license_review_status"] == "pending_review"

    patch_resp = client.patch(
        f"/api/cases/{case['id']}/assets/{asset['id']}/provenance",
        json={"license_review_status": "verified", "source_notes": "Verified open educational license."},
    )
    assert patch_resp.status_code == 200
    updated = patch_resp.json()
    assert updated["license_review_status"] == "verified"
    assert updated["source_notes"] == "Verified open educational license."
    assert updated["source_attribution"] == "The Royal Society"


def test_oversized_upload_returns_413_and_no_partial_file(client, monkeypatch, tmp_path):
    """
    When an upload exceeds MAX_UPLOAD_BYTES:
    - Backend must return HTTP 413
    - No partial file must remain on disk after the rejection
    - No misleading asset record must be created in the database
    """
    from pathlib import Path
    from app.config import get_settings

    # Lower the size limit to 512 bytes for this test
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "512")
    get_settings.cache_clear()

    try:
        case = _create_case(client)

        # Create a file larger than 512 bytes (use real video data = 225 KB >> 512 B)
        oversized_data = read_video_a()
        assert len(oversized_data) > 512, "Test setup: video must be larger than 512 bytes"

        resp = _upload(client, case["id"], filename="oversized.mp4", data=oversized_data)
        assert resp.status_code == 413, f"Expected 413, got {resp.status_code}: {resp.text}"
        assert resp.json()["detail"]["code"] == "FILE_TOO_LARGE"

        # Verify no partial file remains on disk
        settings = get_settings()
        case_media_dir = Path(settings.media_local_dir) / case["id"]
        if case_media_dir.exists():
            leftover_files = list(case_media_dir.iterdir())
            assert len(leftover_files) == 0, (
                f"Partial file(s) left on disk after 413 rejection: {leftover_files}"
            )

        # Verify no misleading asset record was persisted
        assets = client.get(f"/api/cases/{case['id']}/assets").json()
        assert assets == [], f"Expected no asset records after 413 rejection, got: {assets}"
    finally:
        get_settings.cache_clear()
