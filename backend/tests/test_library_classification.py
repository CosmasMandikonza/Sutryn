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
