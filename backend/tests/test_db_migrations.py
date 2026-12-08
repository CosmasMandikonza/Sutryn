from __future__ import annotations

"""
Additive-migration regression tests — dev databases created by earlier builds
must keep working (and keep their rows) as models gain new nullable columns.
"""

import sqlite3

from sqlalchemy import text

from app.db import _ensure_sqlite_migrations


def _make_old_shape_db(path):
    """Create a SQLite DB whose contextcorrection table predates the
    source_sha256 / profile_id / profile_version columns."""
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE contextcorrection (
            id VARCHAR(32) PRIMARY KEY,
            case_id VARCHAR(32) NOT NULL,
            asset_id VARCHAR(32) NOT NULL,
            revision INTEGER NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER NOT NULL,
            corrected_activity VARCHAR NOT NULL,
            reason VARCHAR NOT NULL,
            actor VARCHAR DEFAULT 'local_reviewer',
            created_at DATETIME
        )
        """
    )
    conn.execute(
        """
        INSERT INTO contextcorrection (id, case_id, asset_id, revision, start_ms, end_ms,
                                       corrected_activity, reason, actor, created_at)
        VALUES ('old-row', 'case-1', 'asset-1', 1, 0, 2000, 'object_transfer', 'misread', 'local_reviewer', '2026-01-01')
        """
    )
    conn.commit()
    conn.close()


def test_migration_adds_missing_contextcorrection_columns_and_keeps_rows(tmp_path):
    db_path = tmp_path / "old_dev.db"
    _make_old_shape_db(str(db_path))

    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{db_path}")
    _ensure_sqlite_migrations(engine)

    with engine.connect() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(contextcorrection)")).fetchall()}
        assert {"source_sha256", "profile_id", "profile_version"} <= cols
        rows = conn.execute(text("SELECT id, corrected_activity FROM contextcorrection")).fetchall()
        assert rows == [("old-row", "object_transfer")]
        # New columns readable as NULL for pre-existing rows
        sha = conn.execute(text("SELECT source_sha256 FROM contextcorrection WHERE id='old-row'")).scalar()
        assert sha is None


def test_migration_skips_absent_tables(tmp_path):
    """A fresh engine with no tables must not crash the migration pass."""
    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    _ensure_sqlite_migrations(engine)  # must not raise


def test_migration_idempotent_on_fully_migrated_db(tmp_path):
    db_path = tmp_path / "migrated.db"
    _make_old_shape_db(str(db_path))
    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{db_path}")
    _ensure_sqlite_migrations(engine)
    _ensure_sqlite_migrations(engine)  # second pass must be a no-op


def test_migration_adds_nonnullable_column_with_constant_default(tmp_path):
    """A non-nullable column with a constant default (e.g. temporalwindowrecord
    observation_count) must be added with its DEFAULT — this is exactly the
    column an older dev DB was missing."""
    db_path = tmp_path / "old_windows.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE temporalwindowrecord (
            id VARCHAR(32) PRIMARY KEY,
            case_id VARCHAR(32) NOT NULL,
            asset_id VARCHAR(32) NOT NULL,
            job_id VARCHAR(32) NOT NULL,
            ordinal INTEGER NOT NULL,
            start_ms INTEGER NOT NULL,
            end_ms INTEGER NOT NULL,
            status VARCHAR DEFAULT 'pending',
            clip_relative_path TEXT,
            provider TEXT,
            model TEXT,
            prompt_version TEXT,
            processing_version TEXT,
            validation_notes TEXT,
            error_message TEXT,
            created_at DATETIME,
            updated_at DATETIME
        )
        """
    )
    conn.execute(
        """
        INSERT INTO temporalwindowrecord (id, case_id, asset_id, job_id, ordinal, start_ms, end_ms)
        VALUES ('w1', 'c1', 'a1', 'j1', 0, 0, 8000)
        """
    )
    conn.commit()
    conn.close()

    from sqlalchemy import create_engine

    engine = create_engine(f"sqlite:///{db_path}")
    _ensure_sqlite_migrations(engine)

    with engine.connect() as text_conn:
        cols = {row[1] for row in text_conn.execute(text("PRAGMA table_info(temporalwindowrecord)")).fetchall()}
        assert "observation_count" in cols
        # Pre-existing row keeps its data and reads the defaulted 0
        row = text_conn.execute(text("SELECT id, ordinal, observation_count FROM temporalwindowrecord")).fetchone()
        assert row == ("w1", 0, 0)
