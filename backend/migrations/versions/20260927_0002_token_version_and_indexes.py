"""token version for session revocation, indexes for scale, unique journal numbers

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-27
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

INDEXES = [
    ("ix_invoices_business_date", "invoices", ["business_id", "date"], False),
    ("ix_invoices_converted_to_id", "invoices", ["converted_to_id"], False),
    ("ix_invoice_lines_item_id", "invoice_lines", ["item_id"], False),
    ("ix_payments_business_date", "payments", ["business_id", "date"], False),
    ("ix_expenses_business_date", "expenses", ["business_id", "date"], False),
    ("ix_bank_lines_match", "bank_lines", ["business_id", "match_type", "match_id"], False),
    ("uq_journal_entries_business_number", "journal_entries", ["business_id", "number"], True),
]


def upgrade() -> None:
    # Idempotent: databases bridged from before migrations may already have these from create_all.
    insp = sa.inspect(op.get_bind())
    if "token_version" not in {c["name"] for c in insp.get_columns("users")}:
        op.add_column("users", sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))
    for name, table, cols, unique in INDEXES:
        if name not in {i["name"] for i in insp.get_indexes(table)}:
            op.create_index(name, table, cols, unique=unique)


def downgrade() -> None:
    for name, table, _, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
    with op.batch_alter_table("users") as batch:
        batch.drop_column("token_version")
