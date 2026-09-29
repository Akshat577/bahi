"""Schema migrations, run on every startup.

Alembic owns the schema (backend/migrations). Databases created before Alembic was added are first brought
up to the baseline with the small column patcher below, then stamped, so they carry on from there.
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

NEW_COLUMNS = {
    "businesses": [
        ("next_journal_no", "INTEGER NOT NULL DEFAULT 1"),
        ("credit_note_prefix", "VARCHAR(20) NOT NULL DEFAULT 'CN-'"),
        ("next_credit_note_no", "INTEGER NOT NULL DEFAULT 1"),
        ("debit_note_prefix", "VARCHAR(20) NOT NULL DEFAULT 'DN-'"),
        ("next_debit_note_no", "INTEGER NOT NULL DEFAULT 1"),
        ("lock_date", "DATE"),
    ],
    "parties": [("last_reminded_at", "DATETIME")],
    "invoices": [("against_invoice_id", "INTEGER REFERENCES invoices(id)")],
    "payments": [("account_id", "INTEGER REFERENCES accounts(id)")],
    "expenses": [("account_id", "INTEGER REFERENCES accounts(id)")],
}


def _legacy_upgrade(engine: Engine) -> None:
    insp = inspect(engine)
    with engine.begin() if isinstance(engine, Engine) else _same(engine) as conn:
        for table, columns in NEW_COLUMNS.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in columns:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"  # backend/alembic.ini


def run_migrations(engine: Engine) -> bool:
    """Bring the schema up to date. Returns True if a database from before migrations was bridged."""
    from app.db.session import Base

    cfg = Config(str(ALEMBIC_INI))
    with engine.connect() as connection:
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            # SQLite changes some things by rebuilding a table (copy, drop, rename). With foreign keys on,
            # the drop cascades deletes to every row pointing at that table, e.g. all businesses when `users`
            # is rebuilt. So they're off while migrating (SQLite only allows that outside a transaction),
            # checked before committing, and on again afterwards.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        try:
            with connection.begin():
                if connection.dialect.name == "postgresql":
                    # Several instances may start at once; only one migrates, the rest wait and find nothing to do.
                    connection.execute(text("SELECT pg_advisory_xact_lock(7272727)"))
                insp = inspect(connection)
                pre_alembic = insp.has_table("users") and not insp.has_table("alembic_version")
                cfg.attributes["connection"] = connection
                if pre_alembic:
                    # Tables from before Alembic: add what's missing, then record that the baseline is in place.
                    Base.metadata.create_all(bind=connection)
                    _legacy_upgrade(connection)
                    command.stamp(cfg, "0001")
                command.upgrade(cfg, "head")
                if sqlite and (broken := connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()):
                    raise RuntimeError(f"Migration left rows pointing at nothing, rolled back: {broken[:5]}")
        finally:
            if sqlite:
                connection.exec_driver_sql("PRAGMA foreign_keys=ON")
                connection.commit()
    return pre_alembic


class _same:
    """Lets _legacy_upgrade run on a connection that's already inside a transaction."""

    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self.conn

    def __exit__(self, *exc):
        return False
