from __future__ import annotations

"""
Case-library classification regression tests (product experience pass).
Classification is explicit provenance; the list filter hides development
fixtures and example datasets from the standard library surface.
"""

from sqlmodel import Session

from app.db import get_session
from app.models import Case


def _create(client, title):
    return client.post("/api/cases", json={"title": title}).json()


def _upload(client, case_id: str, filename: str, data):
    import io

    return client.post(
        f"/api/cases/{case_id}/assets",
        files={"file": (filename, io.BytesIO(data), "video/mp4")},
    ).json()["asset"]


def _set_class(client, case_id: str, kind: str | None):
    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    case = req_session.get(Case, __import__("uuid").UUID(case_id))
    case.case_class = kind
    req_session.add(case)
    req_session.commit()
    try:
        next(session_gen)
    except StopIteration:
        pass


def test_classification_filter_hides_fixtures_from_standard(client):
    standard = _create(client, "Clinical Training Case")
    fixture = _create(client, "Issue 6 Processing E2E")
    example = _create(client, "Trainer Example Case")
    _set_class(client, fixture["id"], "development_fixture")
    _set_class(client, example["id"], "example")

    # Default library surface: standard only (null reads as standard)
    resp = client.get("/api/cases?classification=standard")
    assert resp.status_code == 200
    titles = [c["title"] for c in resp.json()]
    assert "Clinical Training Case" in titles
    assert "Issue 6 Processing E2E" not in titles
    assert "Trainer Example Case" not in titles

    # Example collection surfaces the example dataset
    resp = client.get("/api/cases?classification=example")
    assert [c["title"] for c in resp.json()] == ["Trainer Example Case"]

    # Development fixtures remain retrievable explicitly (never deleted)
    resp = client.get("/api/cases?classification=development_fixture")
    assert [c["title"] for c in resp.json()] == ["Issue 6 Processing E2E"]

    # No filter: everything (backwards compatible)
    resp = client.get("/api/cases")
    assert len(resp.json()) == 3

    # case_class exposed on the read model
    assert resp.json()[0].get("case_class") in (None, "standard", "example", "development_fixture")

    # Invalid classification rejected
    assert client.get("/api/cases?classification=bogus").status_code == 422


def test_delete_endpoint_current_limitation_is_documented_and_pinned(client):
    """PR review (product experience pass): DELETE /cases/{id} removes ONLY
    the case row — dependent records and stored files are orphaned. The UI
    deliberately hides the destructive action until safe deletion ships.
    This test PINS the current behavior so a future safe-deletion
    implementation must consciously update it (and this test) together."""
    import os
    from pathlib import Path

    from app.db import get_session

    from tests.conftest import read_video_proc_laparoscopic

    case = _create(client, "Deletion Safety Probe")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    client.post(
        f"/api/cases/{case['id']}/assets/{asset['id']}/process",
        json={"mode": "frames", "sampling_fps": 0.5, "max_frames": 4},
    )
    client.post(
        f"/api/cases/{case['id']}/captures",
        json={"asset_id": asset["id"], "at_ms": 2000, "note": "capture"},
    )

    # Locate one stored derived file that belongs to this case
    settings_media = None
    from app.config import get_settings

    settings_media = Path(get_settings().media_local_dir)
    stored_files_before = list(settings_media.rglob("*")) if settings_media.exists() else []
    assert stored_files_before, "processing should have produced stored files"

    resp = client.delete(f"/api/cases/{case['id']}")
    assert resp.status_code in (200, 204)

    # CURRENT documented behavior: dependent rows are ORPHANED.
    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    from sqlmodel import select as _select

    from app.models import MediaObservation, VideoAsset

    orphan_assets = req_session.exec(
        _select(VideoAsset).where(VideoAsset.case_id == __import__("uuid").UUID(case["id"]))
    ).all()
    orphan_obs = req_session.exec(
        _select(MediaObservation).where(MediaObservation.case_id == __import__("uuid").UUID(case["id"]))
    ).all()
    assert orphan_assets, "PINNED: assets are currently orphaned by delete"
    assert orphan_obs, "PINNED: observations are currently orphaned by delete"

    # CURRENT documented behavior: stored files remain on disk.
    stored_files_after = list(settings_media.rglob("*"))
    assert len(stored_files_after) >= len(stored_files_before), "PINNED: stored files are not cleaned up"

    try:
        next(session_gen)
    except StopIteration:
        pass


def test_development_fixture_cannot_become_example_via_titles(client):
    """Classification is explicit only — nothing infers it from titles, so a
    development fixture can never accidentally surface as an approved public
    example unless a human runs the classification script for it."""
    fixture = _create(client, "Issue 99 E2E Fixture")
    _set_class(client, fixture["id"], "development_fixture")

    examples = client.get("/api/cases?classification=example").json()
    assert fixture["id"] not in [c["id"] for c in examples]
    std = client.get("/api/cases?classification=standard").json()
    assert fixture["id"] not in [c["id"] for c in std]
