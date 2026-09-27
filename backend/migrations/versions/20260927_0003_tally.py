"""tally ledger name mapping and connector sync keys

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-27
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("tally_ledger_names"):
        op.create_table(
            "tally_ledger_names",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("kind", sa.String(length=10), nullable=False),
            sa.Column("ref_id", sa.Integer(), nullable=False),
            sa.Column("tally_name", sa.String(length=200), nullable=True),
            sa.Column("tally_group", sa.String(length=100), nullable=True),
            sa.UniqueConstraint("business_id", "kind", "ref_id"),
        )
        op.create_index("ix_tally_ledger_names_business_id", "tally_ledger_names", ["business_id"])
    if not insp.has_table("tally_sync_keys"):
        op.create_table(
            "tally_sync_keys",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("label", sa.String(length=100), nullable=False),
            sa.Column("key_hash", sa.String(length=64), nullable=False, unique=True),
            sa.Column("prefix", sa.String(length=16), nullable=False),
            sa.Column("created_by", sa.String(length=100), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("last_used_at", sa.DateTime(), nullable=True),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_tally_sync_keys_business_id", "tally_sync_keys", ["business_id"])


def downgrade() -> None:
    op.drop_table("tally_sync_keys")
    op.drop_table("tally_ledger_names")
