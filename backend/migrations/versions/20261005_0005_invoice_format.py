"""invoice format settings on businesses

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-05

Only ADD COLUMN: anything that rebuilds a table on SQLite can cascade-delete data (see docs/architecture.md).
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "invoice_format" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("businesses")}:
        op.add_column("businesses", sa.Column("invoice_format", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("businesses", "invoice_format")
