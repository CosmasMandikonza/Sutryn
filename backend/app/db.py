from __future__ import annotations

from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

import app.models_review  # noqa: F401 — register Sentinel tables
from app.config import get_settings

_engine: "Engine | None" = None  # type: ignore[name-defined]


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        connect_args = {}
        if settings.database_url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        _engine = create_engine(
            settings.database_url,
            connect_args=connect_args,
            echo=False,
        )
    return _engine


_VIDEOASSET_OPTIONAL_COLUMNS: list[tuple[str, str]] = [
    ("source_attribution", "TEXT"),
    ("source_license", "TEXT"),
    ("source_url", "TEXT"),
    ("source_notes", "TEXT"),
    ("license_review_status", "TEXT"),
    ("source_sha256", "TEXT"),
]

_PROCESSINGJOB_OPTIONAL_COLUMNS: list[tuple[str, str]] = [
    ("mode", "VARCHAR DEFAULT 'frames'"),
    ("window_ms", "INTEGER DEFAULT 8000"),
    ("overlap_ms", "INTEGER DEFAULT 2000"),
    ("window_sample_fps", "FLOAT DEFAULT 2.0"),
    ("profile_id", "VARCHAR DEFAULT 'generic_simulation'"),
    ("profile_version", "VARCHAR DEFAULT '1.0.0'"),
    ("windows_total", "INTEGER DEFAULT 0"),
    ("windows_completed", "INTEGER DEFAULT 0"),
    ("windows_failed", "INTEGER DEFAULT 0"),
    ("coverage_status", "VARCHAR DEFAULT 'pending'"),
    ("windows_empty", "INTEGER DEFAULT 0"),
    ("source_sha256", "TEXT"),
    ("prompt_version", "TEXT"),
    ("processing_version", "TEXT"),
    ("coverage_note", "TEXT"),
]


def _ensure_sqlite_migrations(engine) -> None:
    """Safely add additive columns to existing local SQLite databases without data loss."""
    if not str(engine.url).startswith("sqlite"):
        return
    with engine.begin() as conn:
        existing_videoasset = {row[1] for row in conn.execute(text("PRAGMA table_info(videoasset)")).fetchall()}
        for col_name, col_type in _VIDEOASSET_OPTIONAL_COLUMNS:
            if col_name not in existing_videoasset:
                conn.execute(text(f"ALTER TABLE videoasset ADD COLUMN {col_name} {col_type}"))
        existing_job = {row[1] for row in conn.execute(text("PRAGMA table_info(processingjob)")).fetchall()}
        if existing_job:
            for col_name, col_type in _PROCESSINGJOB_OPTIONAL_COLUMNS:
                if col_name not in existing_job:
                    conn.execute(text(f"ALTER TABLE processingjob ADD COLUMN {col_name} {col_type}"))


def create_db_and_tables() -> None:
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    _ensure_sqlite_migrations(engine)


def get_session():
    with Session(get_engine()) as session:
        yield session
