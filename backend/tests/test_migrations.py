import tempfile

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

import app.main  # noqa: F401  (loading the app runs the migrations)
from app.db import Base, engine
from app.migrate import run_migrations


def test_models_and_migrations_agree():
    """Changed app/models.py? Then add a migration: alembic revision --autogenerate -m "..."."""
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn, opts={"compare_type": False}), Base.metadata)
    assert diff == [], f"Models differ from the migrations: {diff}"


def test_database_from_before_alembic_is_upgraded_and_stamped():
    old = create_engine(f"sqlite:///{tempfile.mkdtemp()}/old.db")
    Base.metadata.create_all(old)  # how databases were made before migrations existed
    with old.begin() as conn:
        conn.execute(text("ALTER TABLE parties DROP COLUMN last_reminded_at"))  # and one missed column
    run_migrations(old)
    run_migrations(old)  # a second start changes nothing
    assert "last_reminded_at" in {c["name"] for c in inspect(old).get_columns("parties")}
    with old.connect() as conn:
        assert conn.execute(text("select version_num from alembic_version")).scalar() == "0001"
