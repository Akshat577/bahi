"""Tiny schema upgrader for columns added after launch. `create_all` makes new tables but never alters old ones.

Swap for Alembic once there is production data worth protecting.
"""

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


def upgrade(engine: Engine) -> None:
    insp = inspect(engine)
    with engine.begin() as conn:
        for table, columns in NEW_COLUMNS.items():
            if not insp.has_table(table):
                continue
            have = {c["name"] for c in insp.get_columns(table)}
            for name, ddl in columns:
                if name not in have:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
