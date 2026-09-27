"""email verification and Google sign-in on users

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-27

Plain ADD COLUMN and CREATE INDEX only. A unique *constraint* would make SQLite rebuild the users table
(copy, drop, rename), and dropping it cascades deletes to every business that points at a user.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    columns = {c["name"] for c in insp.get_columns("users")}
    if "email_verified" not in columns:
        op.add_column("users", sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
    if "google_sub" not in columns:
        op.add_column("users", sa.Column("google_sub", sa.String(length=255), nullable=True))
    if "ix_users_google_sub" not in {i["name"] for i in insp.get_indexes("users")}:
        op.create_index("ix_users_google_sub", "users", ["google_sub"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_google_sub", table_name="users")
    op.drop_column("users", "google_sub")
    op.drop_column("users", "email_verified")
