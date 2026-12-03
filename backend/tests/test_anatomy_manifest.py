from __future__ import annotations

"""
Anatomy manifest validation tests (Issue #9 / Workstream B, contract §4).

Validates the committed frontend/public/anatomy/manifest.json:
  - Required source attribution (BodyParts3D CC BY 4.0 + official attribution text)
  - Typed asset structure: structure_id (FMAID), display_label, glb_url,
    source_files, mesh_count
  - Two-asset minimum; missing-mesh detection (sha256 null => uncommitted asset)
  - Profiles map explicitly forbids automatic anatomy association for
    phantom-based profiles (peg_transfer) — clinical truthfulness boundary
"""

import hashlib
import json
from pathlib import Path

import pytest

FRONTEND = Path(__file__).parent.parent.parent / "frontend"
MANIFEST_PATH = FRONTEND / "public" / "anatomy" / "manifest.json"


@pytest.fixture(name="manifest")
def manifest_fixture():
    if not MANIFEST_PATH.exists():
        pytest.skip("anatomy manifest.json not present")
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        return json.load(f)


def test_manifest_source_attribution_bodyparts3d_cc_by(manifest):
    src = manifest["source"]
    assert src["name"] == "BodyParts3D / Anatomography"
    assert src["license"] == "CC BY 4.0"
    assert src["license_url"] == "https://creativecommons.org/licenses/by/4.0/"
    assert src["attribution_required"] is True
    assert "BodyParts3D" in src["official_attribution"]
    assert "dbarchive.biosciencedbc.jp" in src["license_review_note"]
    # Pending-conversion honesty preserved
    assert "Never patient-registered" in src["license_review_note"]


def test_manifest_assets_typed_and_minimum_two(manifest):
    assets = manifest["assets"]
    assert len(assets) >= 2, "contract requires at least two declared structures"
    for a in assets:
        assert a["structure_id"].startswith("FMA"), f"structure_id must be official FMAID: {a}"
        assert a.get("source_fj_element_id"), f"source_fj_element_id required for {a['structure_id']}"
        assert a["display_label"]
        assert a["glb_url"].startswith("/anatomy/")
        assert isinstance(a["source_files"], list) and a["source_files"]
        assert a["mesh_count"] >= 1
        # Unconverted assets must be honest: sha256 null, not a fake hash
        assert a["sha256"] is None or len(a["sha256"]) == 64


def test_manifest_real_meshes_committed_and_verified(manifest):
    """Contract review corr. 5: real converted GLBs must exist on disk with
    verified SHA-256 hashes matching the manifest (release gate passed)."""
    for a in manifest["assets"]:
        assert a["sha256"] is not None and len(a["sha256"]) == 64, (
            f"{a['structure_id']} sha256 must be computed after GLB conversion"
        )
        glb_path = FRONTEND / "public" / a["glb_url"].lstrip("/")
        assert glb_path.exists(), f"GLB file missing on disk: {glb_path}"
        actual_hash = hashlib.sha256(glb_path.read_bytes()).hexdigest()
        assert actual_hash == a["sha256"], (
            f"{a['structure_id']} hash mismatch: manifest={a['sha256'][:12]} actual={actual_hash[:12]}"
        )


def test_manifest_no_automatic_anatomy_for_phantom_profiles(manifest):
    """Clinical truthfulness: peg-transfer phantom has no patient anatomy, so the
    profiles map must explicitly prevent automatic association."""
    profiles = manifest["profiles"]
    assert profiles.get("peg_transfer") is None
    generic = profiles.get("generic_simulation")
    assert generic is not None
    assert "no automatic anatomical association" in generic["note"]
