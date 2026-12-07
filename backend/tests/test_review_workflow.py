from __future__ import annotations

"""
Workstream C/D frontend-support regression tests — Issue #12 contract §6.

Covers the three API surfaces the completed user-facing experience depends on:
  - Simulation Briefing (GET/PUT, free-text-safe JSON migration)
  - Session tool dispatch (allowlist, replay rejection, consequential capture
    confirmation semantics)
  - Deterministic session report draft (findings / captures / decisions,
    honest empty states)

TRUTHFULNESS BOUNDARY: the temporal provider is an injected mock client
factory — these tests are NOT proof of live Gemini API calls.
"""

import io
import json
import uuid
from types import SimpleNamespace
from uuid import UUID

from sqlmodel import Session

from app.models import ProcessingJob
from app.models_review import CheckpointDefinition
from app.services.context_pipeline import run_temporal_pipeline
from app.services.providers import GeminiMultimodalProvider
from tests.conftest import read_video_proc_laparoscopic

ALLOWED_TOOLS = sorted(
    {
        "search_evidence",
        "open_citation",
        "set_playback",
        "seek_source",
        "open_reference_anatomy",
        "focus_structure",
        "capture_source_frame",
        "get_context",
        "get_session_report",
    }
)


def _create_case(client, title: str):
    return client.post("/api/cases", json={"title": title}).json()


def _upload(client, case_id: str, filename: str, data: bytes):
    return client.post(
        f"/api/cases/{case_id}/assets",
        files={"file": (filename, io.BytesIO(data), "video/mp4")},
    ).json()["asset"]


def _dispatch(client, case_id: str, tool: str, request_id: str, **extra):
    payload = {"tool_name": tool, "session_id": "test-session", "request_id": request_id}
    payload.update(extra)
    return client.post(f"/api/cases/{case_id}/session/tools/dispatch", json=payload)


# ---------------------------------------------------------------------------
# 1. Simulation Briefing: defaults, round-trip, non-destructive JSON migration
# ---------------------------------------------------------------------------


def test_report_revisions_immutable_and_markdown_export(client):
    """PR #30 review P1: reports persist as immutable numbered revisions;
    saved snapshots never change; a human-readable Markdown export renders
    findings with provenance and the disclaimer."""
    case = _create_case(client, "Report Revisions")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    client.post(
        f"/api/cases/{case['id']}/captures",
        json={"asset_id": asset["id"], "at_ms": 2000, "note": "rev capture"},
    )

    r1 = client.post(f"/api/cases/{case['id']}/reports/save")
    assert r1.status_code == 201
    assert r1.json()["revision_no"] == 1
    r2 = client.post(f"/api/cases/{case['id']}/reports/save")
    assert r2.json()["revision_no"] == 2

    listing = client.get(f"/api/cases/{case['id']}/reports/revisions").json()
    assert [r["revision_no"] for r in listing] == [2, 1]

    # New evidence AFTER saving must not mutate saved revision 1
    client.post(
        f"/api/cases/{case['id']}/captures",
        json={"asset_id": asset["id"], "at_ms": 6000, "note": "added later"},
    )
    snap1 = client.get(f"/api/cases/{case['id']}/reports/revisions/1").json()
    assert len(snap1["captures"]) == 1
    assert snap1["revision_no"] if "revision_no" in snap1 else True

    # Missing revision -> 404
    assert client.get(f"/api/cases/{case['id']}/reports/revisions/9").status_code == 404

    # Human-readable markdown export
    md = client.get(f"/api/cases/{case['id']}/reports/draft/markdown")
    assert md.status_code == 200
    assert md.headers["content-type"].startswith("text/markdown")
    text = md.text
    assert "Session Review Report" in text
    assert "not clinical findings" in text
    assert "Source captures" in text
    assert "Review decisions" in text
    assert "SHA-256" in text
    if snap1.get("findings"):
        assert "evidence_kind" in md.text or "qa_fixture" in md.text or "Live model" in text


def test_briefing_defaults_and_put_roundtrip(client):
    case = _create_case(client, "Briefing Roundtrip")

    resp = client.get(f"/api/cases/{case['id']}/briefing")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "simulation_only"
    assert data["simulation_objectives"] == "Not provided"
    assert data["equipment_notes"] == "Not provided"
    assert data["title"] == "Briefing Roundtrip"

    resp = client.put(
        f"/api/cases/{case['id']}/briefing",
        json={"simulation_objectives": "Complete 10 peg transfers", "equipment_notes": "Lap trainer, 0deg scope"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["simulation_objectives"] == "Complete 10 peg transfers"
    assert data["equipment_notes"] == "Lap trainer, 0deg scope"

    # Second GET confirms persistence
    resp = client.get(f"/api/cases/{case['id']}/briefing")
    assert resp.json()["simulation_objectives"] == "Complete 10 peg transfers"


def test_briefing_put_never_touches_case_description(client):
    """PR #30 review (binding): briefing fields persist in a dedicated column;
    the user's description — prose OR JSON — is preserved byte-for-byte."""
    case = _create_case(client, "Briefing Migration")
    prose = "Surgeon's own notes: practice suturing on the phantom, not clinical advice."
    resp = client.patch(
        f"/api/cases/{case['id']}",
        json={"title": "Briefing Migration", "description": prose},
    )
    assert resp.status_code == 200

    resp = client.put(
        f"/api/cases/{case['id']}/briefing",
        json={"simulation_objectives": "Suture practice", "equipment_notes": "box trainer"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["simulation_objectives"] == "Suture practice"
    # Description prose is returned VERBATIM — never replaced by briefing JSON
    assert data["description"] == prose

    case_after = client.get(f"/api/cases/{case['id']}").json()
    assert case_after["description"] == prose

    # Second PUT round-trip keeps prose intact
    client.put(f"/api/cases/{case['id']}/briefing", json={"equipment_notes": "0-degree scope"})
    assert client.get(f"/api/cases/{case['id']}").json()["description"] == prose
    b = client.get(f"/api/cases/{case['id']}/briefing").json()
    assert b["simulation_objectives"] == "Suture practice"
    assert b["equipment_notes"] == "0-degree scope"

    # Legacy JSON-in-description cases are read as a fallback without mutation
    case2 = _create_case(client, "Legacy JSON Case")
    client.patch(
        f"/api/cases/{case2['id']}",
        json={"title": "Legacy JSON Case", "description": json.dumps({"simulation_objectives": "legacy objective", "operator": "TS"})},
    )
    b2 = client.get(f"/api/cases/{case2['id']}/briefing").json()
    assert b2["simulation_objectives"] == "legacy objective"
    client.put(f"/api/cases/{case2['id']}/briefing", json={"simulation_objectives": "new objective"})
    b2 = client.get(f"/api/cases/{case2['id']}/briefing").json()
    assert b2["simulation_objectives"] == "new objective"
    stored = json.loads(client.get(f"/api/cases/{case2['id']}").json()["description"])
    assert stored["operator"] == "TS"  # legacy description untouched


def test_capture_identity_is_immutable_and_fresh(client):
    """Two captures at the SAME timestamp must not overwrite each other:
    unique file per capture, fresh source hash, distinct artifacts."""
    case = _create_case(client, "Capture Identity")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())

    r1 = client.post(
        f"/api/cases/{case['id']}/captures",
        json={"asset_id": asset["id"], "at_ms": 2000, "note": "first"},
    )
    r2 = client.post(
        f"/api/cases/{case['id']}/captures",
        json={"asset_id": asset["id"], "at_ms": 2000, "note": "second"},
    )
    assert r1.status_code == 201 and r2.status_code == 201
    c1, c2 = r1.json(), r2.json()
    assert c1["image_url"] != c2["image_url"], "same-ms captures need distinct immutable files"
    assert c1["id"] != c2["id"]
    assert c1["image_sha256"] and c2["image_sha256"]
    # Fresh source hash computed at capture time (64 hex chars)
    assert len(c1["source_sha256"]) == 64
    listing = client.get(f"/api/cases/{case['id']}/captures").json()
    assert len(listing) == 2


# ---------------------------------------------------------------------------
# 2. Session tool dispatch: allowlist, replay, honesty, consequential capture
# ---------------------------------------------------------------------------


def test_session_tools_allowlist_listing(client):
    case = _create_case(client, "Tools Listing")
    resp = client.get(f"/api/cases/{case['id']}/session/tools")
    assert resp.status_code == 200
    assert resp.json() == ALLOWED_TOOLS


def test_tool_dispatch_playback_and_replay_rejection(client):
    case = _create_case(client, "Tools Replay")
    rid = str(uuid.uuid4())

    resp = _dispatch(client, case["id"], "set_playback", rid, params={"state": "playing"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["client_action"] == {"action": "set_playback", "state": "playing"}

    # Replayed request_id is rejected — idempotency ledger is server-side
    resp = _dispatch(client, case["id"], "set_playback", rid, params={"state": "playing"})
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "REPLAYED_REQUEST_ID"


def test_checkpoint_list_carries_question_evidence_revision_history(client):
    """PR #30 review: checkpoint list exposes the educator review QUESTION,
    actual supporting evidence with provenance, server revision, and the
    append-only decision history; decisions POST uses the SERVER revision."""
    case = _create_case(client, "Checkpoint Detail")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    _seed_temporal(client, case["id"], asset["id"])

    # live-model-style definition on the seeded profile
    from app.db import get_session
    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    req_session.add(
        CheckpointDefinition(
            profile_id="generic_simulation",
            profile_version="1.0.0",
            trigger_activity="object_manipulation",
            review_question="Review this manipulation segment - was the action visible and controlled?",
            required_evidence_count=1,
        )
    )
    req_session.commit()
    try:
        next(session_gen)
    except StopIteration:
        pass

    generated = client.post(f"/api/cases/{case['id']}/checkpoints/generate").json()
    # Seeded observations are qa_fixture-classified (no configured key), so
    # generation must NOT fire — this is the provenance gate working.
    assert generated == []

    # Manual educator checkpoint works regardless of fixtures, with NO auto evidence
    manual = client.post(
        f"/api/cases/{case['id']}/checkpoints/manual",
        json={
            "asset_id": asset["id"],
            "start_ms": 2500,
            "review_question": "Was the phantom alignment steady through this span?",
        },
    )
    assert manual.status_code == 201
    body = manual.json()
    assert body["review_question"].startswith("Was the phantom")
    assert body["status"] == "pending_review"

    listing = client.get(f"/api/cases/{case['id']}/checkpoints").json()
    assert len(listing) == 1
    cp = listing[0]
    assert cp["review_question"].startswith("Was the phantom")
    assert cp["state_revision"] == 0
    assert cp["evidence"] == []
    assert cp["decisions"] == []
    assert cp["asset_id"] == asset["id"]

    # Decision via SERVER revision, then history is returned
    ok = client.post(
        f"/api/cases/{case['id']}/checkpoints/{cp['id']}/decisions",
        json={"decision": "confirmed", "note": "verified by educator", "expected_revision": 0},
    )
    assert ok.status_code == 201
    stale = client.post(
        f"/api/cases/{case['id']}/checkpoints/{cp['id']}/decisions",
        json={"decision": "dismissed", "expected_revision": 0},
    )
    assert stale.status_code == 409

    listing = client.get(f"/api/cases/{case['id']}/checkpoints").json()
    cp = listing[0]
    assert cp["status"] == "confirmed"
    assert cp["state_revision"] == 1
    assert len(cp["decisions"]) == 1
    assert cp["decisions"][0]["revision"] == 1
    assert cp["decisions"][0]["note"] == "verified by educator"


def _seed_temporal(client, case_id: str, asset_id: str):
    """Run the temporal pipeline with an injected mock double (qa_fixture provenance)."""
    import json as _json
    from types import SimpleNamespace
    from uuid import UUID as _UUID

    from app.db import get_session
    from app.models import ProcessingJob as _Job
    from app.services.context_pipeline import run_temporal_pipeline as _run
    from app.services.providers import GeminiMultimodalProvider as _Prov

    class _M:
        def __init__(self, rs):
            self.rs = rs
            self.i = 0

        def generate_content(self, *, model, contents, config=None):
            r = self.rs[self.i]
            self.i += 1
            return SimpleNamespace(text=r)

    def _w(start, end, desc):
        return {
            "relative_start_ms": start,
            "relative_end_ms": end,
            "description": desc,
            "visible_instruments": [],
            "visible_actions": [],
            "visibility": "visible",
            "uncertainty_note": "Test content label, not clinical finding.",
            "activity_candidate": "object_manipulation",
        }

    responses = [
        _json.dumps({"observations": [_w(0, 3000, "Slate with text overlay.")]}),
        _json.dumps({"observations": [_w(1000, 5000, "Closure-check overlay.")]}),
    ]
    provider = _Prov(max_retries=1, retry_backoff_seconds=0.0, client_factory=lambda _k: SimpleNamespace(models=_M(responses)))
    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()
    job = _Job(
        case_id=_UUID(case_id),
        asset_id=_UUID(asset_id),
        mode="temporal",
        profile_id="generic_simulation",
        sampling_fps=0.5,
        max_frames=10,
    )
    req_session.add(job)
    req_session.commit()
    req_session.refresh(job)
    _run(job.id, lambda: Session(bind), provider=provider)


def test_tool_ack_ledger_records_actual_outcome(client):
    """Durable case-bound ledger: replay rejected across requests; the ACK
    records the ACTUAL observed outcome; double-ACK and unknown ids rejected."""
    case = _create_case(client, "Tools ACK Ledger")
    rid = str(uuid.uuid4())

    resp = _dispatch(client, case["id"], "set_playback", rid, params={"state": "paused"})
    assert resp.status_code == 200
    assert resp.json()["ack_required"] is True
    assert resp.json()["request_id"] == rid

    # Replay is rejected (durable ledger row exists)
    replay = _dispatch(client, case["id"], "set_playback", rid, params={"state": "paused"})
    assert replay.status_code == 409

    # ACK with the ACTUAL observed outcome
    ack = client.post(
        f"/api/cases/{case['id']}/session/tools/ack",
        json={"request_id": rid, "outcome": "applied", "actual": {"playback_status": "ready"}},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "applied"

    # Double-ACK rejected; unknown request id rejected
    again = client.post(
        f"/api/cases/{case['id']}/session/tools/ack",
        json={"request_id": rid, "outcome": "applied", "actual": {}},
    )
    assert again.status_code == 409
    missing = client.post(
        f"/api/cases/{case['id']}/session/tools/ack",
        json={"request_id": str(uuid.uuid4()), "outcome": "applied", "actual": {}},
    )
    assert missing.status_code == 404

    # The ledger is case-bound: another case cannot ACK this request
    other = _create_case(client, "Other Case")
    cross = client.post(
        f"/api/cases/{other['id']}/session/tools/ack",
        json={"request_id": rid, "outcome": "applied", "actual": {}},
    )
    assert cross.status_code == 404


def test_tool_dispatch_unknown_tool_rejected(client):
    case = _create_case(client, "Tools Unknown")
    resp = _dispatch(client, case["id"], "delete_everything", str(uuid.uuid4()))
    assert resp.status_code == 400
    assert resp.json()["detail"]["code"] == "UNKNOWN_TOOL"


def test_tool_dispatch_invalid_playback_state_fails_honestly(client):
    case = _create_case(client, "Tools Invalid State")
    resp = _dispatch(client, case["id"], "set_playback", str(uuid.uuid4()), params={"state": "rewind"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "failed"


def test_capture_tool_requires_frontend_confirmation_and_persists_nothing(client):
    """capture_source_frame must NOT persist anything — it only returns an
    ack-required client action; persistence happens via the capture endpoint
    after explicit frontend confirmation."""
    case = _create_case(client, "Tools Capture Confirm")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())

    resp = _dispatch(
        client, case["id"], "capture_source_frame", str(uuid.uuid4()),
        asset_id=asset["id"], params={"at_ms": 1000},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["client_action"]["action"] == "capture_source_frame"

    # Nothing persisted until the frontend confirms through the capture API
    listing = client.get(f"/api/cases/{case['id']}/captures").json()
    assert listing == []


def test_get_context_without_temporal_job_reports_unavailable(client):
    case = _create_case(client, "Tools No Context")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())
    resp = _dispatch(
        client, case["id"], "get_context", str(uuid.uuid4()),
        asset_id=asset["id"], params={"asset_id": asset["id"], "at_ms": 2000},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "unavailable"


def test_seek_source_unknown_asset_reports_not_found(client):
    case = _create_case(client, "Tools Seek Unknown")
    resp = _dispatch(
        client, case["id"], "seek_source", str(uuid.uuid4()),
        params={"asset_id": str(uuid.uuid4()), "at_ms": 1500},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "not_found"


# ---------------------------------------------------------------------------
# 3. Session report draft: honest empty state, populated from real records
# ---------------------------------------------------------------------------


def test_report_draft_empty_case_honest_shape(client):
    case = _create_case(client, "Report Empty")
    resp = client.get(f"/api/cases/{case['id']}/reports/draft")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "simulation_review_draft"
    assert data["findings"] == []
    assert data["captures"] == []
    assert data["review_decisions"] == []
    assert data["checkpoints"] == []
    assert "not clinical findings" in data["disclaimer"]
    assert data["case_title"] == "Report Empty"
    assert "generated_at" in data


class _MockWindowModels:
    """Same mocked-SDK contract as temporal tests: one instance across calls."""

    def __init__(self, responses_by_call: list[str]):
        self.responses_by_call = responses_by_call
        self._call_idx = 0

    def generate_content(self, *, model: str, contents: list, config=None):
        response = self.responses_by_call[self._call_idx]
        self._call_idx += 1
        return SimpleNamespace(text=response)


def _window_response(observations: list[dict]) -> str:
    return json.dumps({"observations": observations})


def test_report_draft_populated_from_real_capture_and_temporal_finding(client):
    case = _create_case(client, "Report Populated")
    asset = _upload(client, case["id"], "clip.mp4", read_video_proc_laparoscopic())

    # Real source capture through the review API
    resp = client.post(
        f"/api/cases/{case['id']}/captures",
        json={"asset_id": asset["id"], "at_ms": 1500, "note": "regression capture"},
    )
    assert resp.status_code == 201

    # Real temporal finding through the pipeline (mocked provider contract)
    from app.db import get_session

    session_gen = client.app.dependency_overrides[get_session]()
    req_session: Session = next(session_gen)
    bind = req_session.get_bind()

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
        _window_response([]),
    ]
    provider = GeminiMultimodalProvider(
        max_retries=1,
        retry_backoff_seconds=0.0,
        client_factory=lambda _k: SimpleNamespace(models=_MockWindowModels(responses)),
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

    resp = client.get(f"/api/cases/{case['id']}/reports/draft")
    assert resp.status_code == 200
    data = resp.json()

    assert len(data["captures"]) == 1
    capture = data["captures"][0]
    assert capture["at_ms"] == 1500
    assert capture["note"] == "regression capture"
    assert capture["image_url"].startswith("/media/")

    assert len(data["findings"]) >= 1
    finding = data["findings"][0]
    assert finding["recording"] == "clip.mp4"
    assert finding["activity"] == "object_manipulation"
    assert finding["visibility"] == "visible"
    assert finding["asset_id"] == asset["id"]

    asset_hash = data["source_hashes"].get(asset["id"])
    assert asset_hash and len(asset_hash) == 64
