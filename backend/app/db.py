from __future__ import annotations

from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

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
]


def _ensure_sqlite_migrations(engine) -> None:
    """Safely add additive columns to existing local SQLite databases without data loss."""
    if not str(engine.url).startswith("sqlite"):
        return
    with engine.begin() as conn:
        rows = conn.execute(text("PRAGMA table_info(videoasset)")).fetchall()
        existing = {row[1] for row in rows}
        for col_name, col_type in _VIDEOASSET_OPTIONAL_COLUMNS:
            if col_name not in existing:
                conn.execute(text(f"ALTER TABLE videoasset ADD COLUMN {col_name} {col_type}"))


def create_db_and_tables() -> None:
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    _ensure_sqlite_migrations(engine)


def get_session():
    with Session(get_engine()) as session:
        yield session
