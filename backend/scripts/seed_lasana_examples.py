from __future__ import annotations

"""
Seed the two LASANA competition example cases (CC BY 4.0, OPARA-1046):
  PRIMARY   — Laparoscopic Suturing & Knot Tying (suture_and_knot profile)
  SECONDARY — Laparoscopic Peg Transfer (peg_transfer profile)

Portable: works on Windows, Linux and Docker. Media directory and backend
URL are configurable; recordings are verified by SHA-256 identity so
incomplete previous ingestion attempts are detected and completed instead
of silently skipped by title.

Acquisition (one-time; media is NOT committed to git — test_data/lasana/
is gitignored):
  1. Download ONLY the example archive (do not fetch the full dataset):
       curl -L -o test_data/lasana/lasana_examples.zip \
         https://opara.zih.tu-dresden.de/bitstreams/b58fc1a1-91ea-4934-bb61-16a8f1674d4e/download
  2. Extract the two recordings used here and remux MKV -> MP4
     (H.264 yuv420p, faststart) for browser playback:
       ffmpeg -i example_videos/SutureAndKnot.mkv -c copy -movflags +faststart SutureAndKnot.mp4
       ffmpeg -i example_videos/PegTransfer.mkv   -c copy -movflags +faststart PegTransfer.mp4
     Frame-review each recording for identifiable information BEFORE use.
  3. License: CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/) —
     attribution recorded on every asset via the provenance API.

Seed (backend running):
  python scripts/seed_lasana_examples.py \
      --media-dir ../test_data/lasana [--backend-url http://127.0.0.1:8000]
Environment: LASANA_MEDIA_DIR, SUTRYN_BACKEND_URL.
Deterministic preprocessing only — this script NEVER triggers paid AI
requests; temporal analysis stays honest-offline without credentials and
is run separately by an operator who chooses to pay for it.
"""

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

BASE_DEFAULT = os.environ.get("SUTRYN_BACKEND_URL", "http://127.0.0.1:8000")
MEDIA_DEFAULT = os.environ.get("LASANA_MEDIA_DIR", "../test_data/lasana")

CASES = [
    {
        "title": "Laparoscopic Suturing & Knot Tying",
        "procedure_type": "laparoscopic suturing",
        "description": (
            "Example case: physical box-trainer suturing and knot-tying task. "
            "Source: LASANA dataset (nct-tso), TU Dresden OPARA repository — "
            "https://doi.org/10.25532/OPARA-1046 — CC BY 4.0. Independently "
            "reviewed for identifiable information before ingestion."
        ),
        "filename": "SutureAndKnot.mp4",
        "profile": "suture_and_knot",
        "objectives": (
            "Practice a secure laparoscopic knot: keep the thread under visible "
            "tension, maintain instrument triangulation and complete both throws "
            "without losing the needle."
        ),
        "equipment": "Box trainer, 0-degree laparoscope, needle driver, grasping forceps, suture with pre-tied loop.",
    },
    {
        "title": "Laparoscopic Peg Transfer",
        "procedure_type": "laparoscopic peg transfer",
        "description": (
            "Example case: physical box-trainer peg-transfer task. "
            "Source: LASANA dataset (nct-tso), TU Dresden OPARA repository — "
            "https://doi.org/10.25532/OPARA-1046 — CC BY 4.0."
        ),
        "filename": "PegTransfer.mp4",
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


def upload_multipart(url: str, filepath: Path):
    boundary = "lasanaboundary7351"
    data = filepath.read_bytes()
    body = (
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filepath.name}\"\r\n"
        f"Content-Type: video/mp4\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}, method="POST"
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


def sha256_of(filepath: Path) -> str:
    h = hashlib.sha256()
    with filepath.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--media-dir", default=MEDIA_DEFAULT, help="Directory holding the remuxed MP4 recordings")
    parser.add_argument("--backend-url", default=BASE_DEFAULT, help="Base URL of the Sutryn backend")
    args = parser.parse_args()

    media_dir = Path(args.media_dir).resolve()
    base = args.backend_url.rstrip("/")

    # Validate required files BEFORE creating anything.
    specs_ready = []
    missing = []
    for spec in CASES:
        path = media_dir / spec["filename"]
        if not path.is_file() or path.stat().st_size == 0:
            missing.append(str(path))
            continue
        specs_ready.append((spec, path, sha256_of(path)))
    if missing:
        print("REFUSED — required recordings missing or empty:")
        for m in missing:
            print("  ", m)
        print("Acquire per the instructions in this script's docstring, then re-run.")
        sys.exit(2)

    def get_all_cases():
        with urllib.request.urlopen(f"{base}/api/cases", timeout=60) as r:
            return json.load(r)

    def find_asset_by_hash(case_id: str, sha: str):
        with urllib.request.urlopen(f"{base}/api/cases/{case_id}/assets", timeout=60) as r:
            for a in json.load(r):
                if a.get("source_sha256") == sha:
                    return a
        return None

    for spec, path, sha in specs_ready:
        # Recovery: find a previous ingestion attempt by title, then verify by
        # recording identity (source hash) — never skip on title alone.
        existing = [c for c in get_all_cases() if c["title"] == spec["title"]]
        case = existing[0] if existing else request_json(
            "POST", f"{base}/api/cases",
            {"title": spec["title"], "procedure_type": spec["procedure_type"], "description": spec["description"]},
        )
        case_id = case["id"]

        asset = find_asset_by_hash(case_id, sha)
        if asset is None:
            print(f"[{spec['title'][:40]}] uploading {path.name} (sha256 {sha[:12]}…)")
            up = upload_multipart(f"{base}/api/cases/{case_id}/assets", path)
            asset = up["asset"]
            if asset.get("source_sha256") and asset["source_sha256"] != sha:
                print("REFUSED — uploaded recording identity does not match the local file.")
                sys.exit(3)
        else:
            print(f"[{spec['title'][:40]}] recording already present (hash match)")

        # Provenance: source attribution + license + transformation history
        prov = urllib.request.Request(
            f"{base}/api/cases/{case_id}/assets/{asset['id']}/provenance",
            data=json.dumps({
                "source_attribution": "LASANA dataset (nct-tso), TU Dresden",
                "source_license": "CC BY 4.0",
                "source_url": "https://doi.org/10.25532/OPARA-1046",
                "source_notes": (
                    "Physical trainer recording; independently reviewed for identifiable "
                    "information. Transformation: MKV remuxed to MP4 (stream copy, no re-encode)."
                ),
                "license_review_status": "verified",
            }).encode(),
            headers={"Content-Type": "application/json"},
            method="PATCH",
        )
        with urllib.request.urlopen(prov, timeout=60) as r:
            json.load(r)

        # Deterministic preprocessing + brief only when this is a NEW asset
        # (recovery path: an already-analyzed asset keeps its processing).
        if asset.get("analysis_status") == "not_indexed":
            request_json(
                "POST",
                f"{base}/api/cases/{case_id}/assets/{asset['id']}/process",
                {"mode": "frames", "sampling_fps": 0.5, "max_frames": 24, "profile_id": spec["profile"]},
            )
        request_json(
            "PUT",
            f"{base}/api/cases/{case_id}/briefing",
            {"simulation_objectives": spec["objectives"], "equipment_notes": spec["equipment"]},
        )
        print(f"[{spec['title'][:40]}] case {case_id} ready")

    # Classify as examples via the explicit provenance script (human-run by
    # design — an accidental fixture can never become a public example).
    import subprocess

    ids = []
    all_cases = get_all_cases()
    for spec, _path, _sha in specs_ready:
        ids.extend(c["id"] for c in all_cases if c["title"] == spec["title"])
    subprocess.run(
        [sys.executable, str(Path(__file__).parent / "classify_library_cases.py"), "--set-example", *ids],
        check=True,
        env={**os.environ, "PYTHONPATH": str(Path(__file__).parent.parent)},
    )
    print(f"done: {len(ids)} LASANA example case(s) ready")


if __name__ == "__main__":
    main()
