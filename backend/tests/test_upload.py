from __future__ import annotations

"""Tests for the video upload API (Issue #5)."""

import io
import uuid

from tests.conftest import make_video_bytes


def _create_case(client, title="Upload Test Case"):
    return client.post("/api/cases", json={"title": title}).json()


def _upload(client, case_id: str, filename="sim_a.mp4", data=None):
    if data is None:
        data = make_video_bytes()
    return client.post(
        f"/api/cases/{case_id}/assets",
        files={"file": (filename, io.BytesIO(data), "video/mp4")},
    )


def test_upload_video(client):
    case = _create_case(client)
    resp = _upload(client, case["id"])
    assert resp.status_code == 201
    body = resp.json()
    assert body["asset"]["status"] == "queued"
    assert body["asset"]["original_filename"] == "sim_a.mp4"
    assert body["asset"]["size_bytes"] > 0
    assert body["stream_url"].startswith("/media/")
    # stream_url must also be on the asset itself
    assert body["asset"]["stream_url"].startswith("/media/")


def test_upload_persists_across_requests(client):
    """AT-3: uploaded asset must be retrievable after the initial request."""
    case = _create_case(client)
    upload_resp = _upload(client, case["id"])
    asset_id = upload_resp.json()["asset"]["id"]
    get_resp = client.get(f"/api/cases/{case['id']}/assets/{asset_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == asset_id


def test_list_assets_for_case(client):
    case = _create_case(client)
    _upload(client, case["id"], filename="a.mp4")
    _upload(client, case["id"], filename="b.mp4")
    resp = client.get(f"/api/cases/{case['id']}/assets")
    assert resp.status_code == 200
    names = [a["original_filename"] for a in resp.json()]
    assert "a.mp4" in names
    assert "b.mp4" in names


def test_two_cases_asset_isolation(client):
    """AT-5: assets uploaded to case A must not appear under case B."""
    case_a = _create_case(client, "Case A")
    case_b = _create_case(client, "Case B")
    _upload(client, case_a["id"], filename="video_a.mp4")
    _upload(client, case_b["id"], filename="video_b.mp4")

    assets_a = client.get(f"/api/cases/{case_a['id']}/assets").json()
    assets_b = client.get(f"/api/cases/{case_b['id']}/assets").json()
    assert len(assets_a) == 1
    assert len(assets_b) == 1
    assert assets_a[0]["original_filename"] == "video_a.mp4"
    assert assets_b[0]["original_filename"] == "video_b.mp4"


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
    case = _create_case(client)
    resp = client.post(
        f"/api/cases/{case['id']}/assets",
        files={"file": ("report.pdf", io.BytesIO(b"%PDF-1.4 corrupt content"), "application/pdf")},
    )
    assert resp.status_code == 415
    assert resp.json()["detail"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_upload_renamed_file_works(client):
    """AT-7: renaming the file should not break upload — no hardcoded filenames."""
    case = _create_case(client)
    resp = _upload(client, case["id"], filename="appendectomy_sim_v2.mp4")
    assert resp.status_code == 201
    assert resp.json()["asset"]["original_filename"] == "appendectomy_sim_v2.mp4"


def test_media_stream_url_accessible(client):
    """AT-4: the stream_url returned should be accessible via GET."""
    case = _create_case(client)
    upload_resp = _upload(client, case["id"])
    stream_url = upload_resp.json()["stream_url"]
    media_resp = client.get(stream_url)
    assert media_resp.status_code == 200


def test_delete_asset(client):
    case = _create_case(client)
    asset_id = _upload(client, case["id"]).json()["asset"]["id"]
    del_resp = client.delete(f"/api/cases/{case['id']}/assets/{asset_id}")
    assert del_resp.status_code == 204
    get_resp = client.get(f"/api/cases/{case['id']}/assets/{asset_id}")
    assert get_resp.status_code == 404
