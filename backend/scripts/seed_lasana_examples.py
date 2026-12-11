from __future__ import annotations

"""
Seed the two LASANA competition example cases (CC BY 4.0, OPARA-1046):
  PRIMARY   — Laparoscopic Suturing & Knot Tying (suture_and_knot profile)
  SECONDARY — Laparoscopic Peg Transfer (peg_transfer profile)

Uses the SAME public ingestion APIs the product exposes (case create,
asset upload, provenance, frames processing, briefing PUT) plus the
explicit classification script for the example collection. No hardcoded
observations, timestamps or AI output — AI states remain honest offline
without credentials.

Run AFTER the backend is up:  python scripts/seed_lasana_examples.py
Idempotent: re-runs skip already-present recordings (matched by title).
"""

import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8000"
LASANA_DIR = r"C:/Users/cmandikonza/Downloads/Sutryn/test_data/lasana"

CASES = [
    {
        "title": "Laparoscopic Suturing & Knot Tying (LASANA example, CC BY 4.0)",
        "procedure_type": "laparoscopic suturing",
        "description": (
            "Example case: physical box-trainer suturing and knot-tying task. "
            "Source: LASANA dataset (nct-tso), TU Dresden OPARA repository — "
            "https://doi.org/10.25532/OPARA-1046 — CC BY 4.0. Independently "
            "reviewed for identifiable information before ingestion."
        ),
        "file": LASANA_DIR + r"\SutureAndKnot.mp4",
        "profile": "suture_and_knot",
        "objectives": (
            "Practice a secure laparoscopic knot: keep the thread under visible "
            "tension, maintain instrument triangulation and complete both throws "
            "without losing the needle."
        ),
        "equipment": "Box trainer, 0-degree laparoscope, needle driver, grasping forceps, suture with pre-tied loop.",
    },
    {
        "title": "Laparoscopic Peg Transfer (LASANA example, CC BY 4.0)",
        "procedure_type": "laparoscopic peg transfer",
        "description": (
            "Example case: physical box-trainer peg-transfer task. "
            "Source: LASANA dataset (nct-tso), TU Dresden OPARA repository — "
            "https://doi.org/10.25532/OPARA-1046 — CC BY 4.0."
        ),
        "file": LASANA_DIR + r"\PegTransfer.mp4",
        "profile": "peg_transfer",
        "objectives": (
            "Transfer every object between pegs under laparoscopic view, keeping "
            "instrument tips visible and minimizing drops."
        ),
        "equipment": "Box trainer, 0-degree laparoscope, grasping forceps, peg board with rings.",
    },
]


def request_json(method: str, url: str, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method=method)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)


def upload_multipart(url: str, filepath: str, filename: str):
    boundary = "lasanaboundary7351"
    with open(filepath, "rb") as f:
        data = f.read()
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
        f"Content-Type: video/mp4\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def main() -> None:
    created = []
    for spec in CASES:
        existing = request_json("GET", f"{BASE}/api/cases")
        match = next((c for c in existing if c["title"] == spec["title"]), None)
        if match:
            print(f"SKIP (already present): {spec['title'][:60]}")
            created.append(match)
            continue
        case = request_json("POST", f"{BASE}/api/cases", {"title": spec["title"], "procedure_type": spec["procedure_type"], "description": spec["description"]})
        up = upload_multipart(f"{BASE}/api/cases/{case['id']}/assets", spec["file"], spec["file"].split("\\")[-1])
        asset = up["asset"]
        print(f"asset: {asset['id']} status={asset['status']} dur={asset['duration_seconds']}s")

        # Dataset provenance (factual attribution, kept on the asset record)
        prov = urllib.request.Request(
            f"{BASE}/api/cases/{case['id']}/assets/{asset['id']}/provenance",
            data=json.dumps({
                "source_attribution": "LASANA dataset (nct-tso), TU Dresden",
                "source_license": "CC BY 4.0",
                "source_url": "https://doi.org/10.25532/OPARA-1046",
                "source_notes": "Example physical trainer recording; independently reviewed for identifiable information.",
                "license_review_status": "verified",
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urllib.request.urlopen(prov, timeout=60) as r:
            json.load(r)

        # Deterministic preprocessing (thumbnails + pixel/audio events). AI
        # analysis stays honest-offline unless a key is configured.
        proc = request_json(
            "POST",
            f"{BASE}/api/cases/{case['id']}/assets/{asset['id']}/process",
            {"mode": "frames", "sampling_fps": 0.5, "max_frames": 24, "profile_id": spec["profile"]},
        )
        print(f"processing job: {proc['id']} {proc['status']}")

        # Editable session objectives (briefing) — meaningful, human-editable
        request_json(
            "PUT",
            f"{BASE}/api/cases/{case['id']}/briefing",
            {"simulation_objectives": spec["objectives"], "equipment_notes": spec["equipment"]},
        )
        created.append(case)

    # Classify as examples via the explicit provenance script
    import subprocess

    ids = [c["id"] for c in created]
    subprocess.run([sys.executable, "scripts/classify_library_cases.py", "--set-example", *ids], check=True)
    print(f"done: {len(created)} LASANA example case(s) ready")


if __name__ == "__main__":
    main()
