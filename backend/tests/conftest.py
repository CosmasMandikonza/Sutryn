from __future__ import annotations

"""
Shared pytest fixtures for Sutryn backend tests.
"""

import io
import os
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.db import get_session
from app.main import create_app


@pytest.fixture(name="client")
def client_fixture(tmp_path, monkeypatch):
    """Return a TestClient backed by an in-memory SQLite DB and tmp media dir."""
    # Point media dir at a temp directory
    monkeypatch.setenv("MEDIA_LOCAL_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("DATABASE_URL", "sqlite://")

    # Clear settings cache so env changes take effect
    from app.config import get_settings
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)

    def override_session():
        with Session(engine) as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_session] = override_session

    (tmp_path / "media").mkdir(parents=True, exist_ok=True)

    with TestClient(app) as c:
        yield c

    get_settings.cache_clear()


def make_video_bytes(size: int = 512) -> bytes:
    """
    Return minimal bytes that pass our MP4 magic sniff.
    The ftyp box at offset 4 satisfies the _MAGIC check.
    This is NOT a playable video — explicitly for testing upload/persist only.
    """
    # Build a minimal valid-looking ISO BMFF ftyp box header
    # Box size (4 bytes BE) + 'ftyp' (4 bytes) + 'isom' brand (4 bytes) + version (4 bytes)
    box_size = 16
    header = (
        box_size.to_bytes(4, "big")  # size field
        + b"ftyp"                     # box type
        + b"isom"                     # major brand
        + b"\x00\x00\x00\x00"         # minor version
    )
    padding = b"\x00" * (size - len(header))
    return header + padding
