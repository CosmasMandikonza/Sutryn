from __future__ import annotations

"""Tests for the Cases CRUD API (Issue #4)."""

import uuid


def test_create_case(client):
    resp = client.post("/api/cases", json={"title": "Appendectomy Sim A"})
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "Appendectomy Sim A"
    assert "id" in data
    assert data["procedure_type"] is None


def test_create_case_with_procedure(client):
    resp = client.post(
        "/api/cases",
        json={"title": "VATS Lobectomy", "procedure_type": "thoracic", "description": "Left upper lobe"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["procedure_type"] == "thoracic"
    assert data["description"] == "Left upper lobe"


def test_list_cases_empty(client):
    resp = client.get("/api/cases")
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_cases_multiple(client):
    client.post("/api/cases", json={"title": "Case Alpha"})
    client.post("/api/cases", json={"title": "Case Beta"})
    resp = client.get("/api/cases")
    assert resp.status_code == 200
    titles = [c["title"] for c in resp.json()]
    assert "Case Alpha" in titles
    assert "Case Beta" in titles
    assert len(titles) == 2


def test_get_case(client):
    created = client.post("/api/cases", json={"title": "Get Test"}).json()
    resp = client.get(f"/api/cases/{created['id']}")
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


def test_get_case_not_found(client):
    fake_id = str(uuid.uuid4())
    resp = client.get(f"/api/cases/{fake_id}")
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "NOT_FOUND"


def test_update_case(client):
    created = client.post("/api/cases", json={"title": "Original"}).json()
    resp = client.patch(f"/api/cases/{created['id']}", json={"title": "Updated"})
    assert resp.status_code == 200
    assert resp.json()["title"] == "Updated"


def test_delete_case(client):
    created = client.post("/api/cases", json={"title": "To Delete"}).json()
    del_resp = client.delete(f"/api/cases/{created['id']}")
    assert del_resp.status_code == 204
    get_resp = client.get(f"/api/cases/{created['id']}")
    assert get_resp.status_code == 404


def test_create_case_title_required(client):
    resp = client.post("/api/cases", json={})
    assert resp.status_code == 422


def test_two_cases_isolated(client):
    """AT-5: two cases must be fully isolated."""
    case_a = client.post("/api/cases", json={"title": "Case A"}).json()
    case_b = client.post("/api/cases", json={"title": "Case B"}).json()
    assert case_a["id"] != case_b["id"]
    list_resp = client.get("/api/cases")
    assert len(list_resp.json()) == 2
