"""Engine, session factory and the schema upgrade SQLite forces on us.

The record table started life with every analysis field NOT NULL, back when a row could
only exist after a verdict. Rows are now written before analysis, and SQLite cannot relax
a column constraint in place, so startup rebuilds that one table when it finds the old
shape. Anything else that needs a migration should go through Alembic.
"""

import logging
from collections.abc import Iterator
from datetime import datetime, timezone

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


def _engine_kwargs(url: str) -> dict:
    if url.startswith("sqlite"):
        # A file-backed SQLite database is shared between the request thread and the
        # background refresh, so the connection check has to be relaxed.
        return {"connect_args": {"check_same_thread": False}, "pool_pre_ping": True}
    if url.startswith("postgresql"):
        # Neon and Supabase both hand out a pgbouncer pooled URL. psycopg3 switches to
        # server-side prepared statements after a few executions of the same query, and a
        # transaction-mode pooler can serve the next one from a different backend, which
        # fails at run time rather than at connect time. Turning them off costs a little
        # planning work per statement and removes that whole class of error.
        return {"connect_args": {"prepare_threshold": None}, "pool_pre_ping": True}
    return {"pool_pre_ping": True}


engine = create_engine(settings.DATABASE_URL, **_engine_kwargs(settings.DATABASE_URL))

SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


SCAN_TABLE = "scan_records"
REBUILD_TABLE = "scan_records__preupgrade"

# Columns added after the first release, with the definition used when they are missing.
_ADDED_SCAN_COLUMNS: dict[str, str] = {
    "analysis_status": "VARCHAR(30) NOT NULL DEFAULT 'PENDING_ANALYSIS'",
    "analysis_model": "VARCHAR(100)",
    "analysis_error": "TEXT",
    "verdict_source": "VARCHAR(20)",
    "analysis_latency_ms": "INTEGER",
}

# These were NOT NULL while a record could only exist after a verdict.
_LEGACY_REQUIRED_COLUMNS = (
    "classification",
    "subject_name",
    "verdict",
    "confidence_score",
    "executive_summary",
    "properties_json",
)

_REBUILT_DDL = f"""
CREATE TABLE {REBUILD_TABLE} (
    id INTEGER NOT NULL,
    scan_ref VARCHAR(50) NOT NULL,
    user_id INTEGER,
    classification VARCHAR(100),
    subject_name VARCHAR(255),
    verdict VARCHAR(100),
    confidence_score INTEGER,
    executive_summary TEXT,
    properties_json TEXT,
    regulatory_alignment TEXT,
    protocol_action TEXT,
    image_filename VARCHAR(255),
    created_at DATETIME NOT NULL,
    analysis_status VARCHAR(30) NOT NULL DEFAULT 'PENDING_ANALYSIS',
    analysis_model VARCHAR(100),
    analysis_error TEXT,
    verdict_source VARCHAR(20),
    analysis_latency_ms INTEGER,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id)
)
"""

# Legacy rows were written by the placeholder engine, and their verdicts were never photo
# verified. They are carried across as completed so they stay readable, and stamped with
# that engine's name so the portal can label them instead of presenting them as audits.
_COPY_LEGACY_ROWS = f"""
INSERT INTO {REBUILD_TABLE} (
    id, scan_ref, user_id, classification, subject_name, verdict, confidence_score,
    executive_summary, properties_json, regulatory_alignment, protocol_action,
    image_filename, created_at, analysis_status, analysis_model
)
SELECT
    id, scan_ref, user_id, classification, subject_name, verdict, confidence_score,
    executive_summary, properties_json, regulatory_alignment, protocol_action,
    image_filename, created_at, 'COMPLETED', 'placeholder_engine'
FROM {SCAN_TABLE}
"""


def ensure_schema_columns(bind: Engine | None = None) -> None:
    """Bring an existing database up to the current record schema.

    Safe to call on every start: a database that already has the current shape is left
    untouched, and calling it twice in a row changes nothing the second time.
    """
    active = bind or engine
    tables = inspect(active).get_table_names()
    if SCAN_TABLE not in tables:
        return

    columns = {column["name"]: column for column in inspect(active).get_columns(SCAN_TABLE)}
    if any(
        not columns.get(name, {"nullable": True})["nullable"] for name in _LEGACY_REQUIRED_COLUMNS
    ):
        _rebuild_scan_table(active)
        columns = {column["name"]: column for column in inspect(active).get_columns(SCAN_TABLE)}

    missing = {name: ddl for name, ddl in _ADDED_SCAN_COLUMNS.items() if name not in columns}
    if not missing:
        return

    with active.begin() as conn:
        for name, ddl in missing.items():
            logger.info("Adding missing column %s.%s", SCAN_TABLE, name)
            conn.execute(text(f"ALTER TABLE {SCAN_TABLE} ADD COLUMN {name} {ddl}"))


def _rebuild_scan_table(bind: Engine) -> None:
    if bind.dialect.name != "sqlite":
        # Every other engine can relax a constraint with a normal ALTER TABLE; the
        # rewrite below is the SQLite workaround and must not run elsewhere.
        logger.warning(
            "%s still has the 1.0 NOT NULL constraints; migrate it before serving traffic",
            SCAN_TABLE,
        )
        return

    logger.warning("Rebuilding %s to relax the 1.0 column constraints", SCAN_TABLE)
    with bind.begin() as conn:
        conn.execute(text(f"DROP TABLE IF EXISTS {REBUILD_TABLE}"))
        conn.execute(text(_REBUILT_DDL))
        conn.execute(text(_COPY_LEGACY_ROWS))
        conn.execute(text(f"DROP TABLE {SCAN_TABLE}"))
        conn.execute(text(f"ALTER TABLE {REBUILD_TABLE} RENAME TO {SCAN_TABLE}"))
        # The rename drops the original index, so it is recreated here. Unique matters:
        # the scan reference is the reference a grower quotes to an inspector.
        conn.execute(
            text(
                f"CREATE UNIQUE INDEX IF NOT EXISTS ix_{SCAN_TABLE}_scan_ref "
                f"ON {SCAN_TABLE} (scan_ref)"
            )
        )
