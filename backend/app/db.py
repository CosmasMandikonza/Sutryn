from __future__ import annotations

from sqlalchemy import text
from sqlmodel import Session, SQLModel, create_engine

import app.models  # noqa: F401 — register all app tables in SQLModel.metadata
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


def _default_literal(column) -> str | None:
    """SQLite-safe DEFAULT literal for a non-nullable column with a constant
    Python-side default. None when no safe literal can be derived (callables,
    no default) — such columns cannot be added to a populated table."""
    arg = getattr(column.default, "arg", None) if column.default is not None else None
    if arg is None or callable(arg):
        return None
    if isinstance(arg, bool):
        return "1" if arg else "0"
    if isinstance(arg, (int, float)):
        return str(arg)
    if isinstance(arg, str):
        return "'" + arg.replace("'", "''") + "'"
    return None


def _ensure_sqlite_migrations(engine) -> None:
    """
    Generic additive migration for existing local SQLite databases: add any
    model column missing from an existing table, driven by SQLModel metadata
    so new model fields migrate older dev databases automatically.

    Only nullable columns, or non-nullable columns with constant defaults, can
    be added safely; anything else is left for create_all on fresh databases.
    Tables that do not exist yet are owned entirely by create_all.
    """
    if not str(engine.url).startswith("sqlite"):
        return
    with engine.begin() as conn:
        for table_name, table in SQLModel.metadata.tables.items():
            existing = {row[1] for row in conn.execute(text(f'PRAGMA table_info("{table_name}")')).fetchall()}
            if not existing:
                continue
            for column in table.columns:
                if column.name in existing:
                    continue
                stmt = f'ALTER TABLE "{table_name}" ADD COLUMN "{column.name}" {column.type.compile(dialect=engine.dialect)}'
                if not column.nullable:
                    literal = _default_literal(column)
                    if literal is None:
                        continue  # cannot add safely — never risk data loss
                    stmt += f" DEFAULT {literal}"
                conn.execute(text(stmt))


def _backfill_evidence_kinds(engine) -> None:
    """
    Classify pre-existing rows that predate evidence_kind (PR #30 P0 review).
    Deterministic FFmpeg artifacts can never be model output; model-class rows
    from unconfigured runs are classified as qa_fixture (conservative truth).
    Idempotent: only NULL rows are touched.
    """
    from app.evidence import EVIDENCE_DETERMINISTIC, classify_provider

    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE mediaobservation SET evidence_kind = :det "
                "WHERE evidence_kind IS NULL AND modality NOT IN ('ai_observation', 'transcript_segment')"
            ),
            {"det": EVIDENCE_DETERMINISTIC},
        )
        conn.execute(
            text(
                "UPDATE mediaobservation SET evidence_kind = :det "
                "WHERE evidence_kind IS NULL AND modality IN ('ai_observation', 'transcript_segment') "
                "AND (provider IS NULL OR lower(provider) IN ('ffmpeg', 'ffmpeg_preprocessor', 'deterministic', ''))"
            ),
            {"det": EVIDENCE_DETERMINISTIC},
        )
        for provider, kind in conn.execute(
            text(
                "SELECT DISTINCT provider, evidence_kind FROM mediaobservation "
                "WHERE evidence_kind IS NULL AND modality IN ('ai_observation', 'transcript_segment')"
            )
        ).fetchall():
            conn.execute(
                text("UPDATE mediaobservation SET evidence_kind = :k WHERE provider = :p AND evidence_kind IS NULL"),
                {"k": classify_provider(provider), "p": provider},
            )
        for provider, kind in conn.execute(
            text("SELECT DISTINCT provider, evidence_kind FROM temporalobservation WHERE evidence_kind IS NULL")
        ).fetchall():
            conn.execute(
                text("UPDATE temporalobservation SET evidence_kind = :k WHERE provider = :p AND evidence_kind IS NULL"),
                {"k": classify_provider(provider), "p": provider},
            )


def create_db_and_tables() -> None:
    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    _ensure_sqlite_migrations(engine)
    _backfill_evidence_kinds(engine)


def get_session():
    with Session(get_engine()) as session:
        yield session
