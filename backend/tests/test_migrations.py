import tempfile

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

import app.main  # noqa: F401  (loading the app runs the migrations)
from app.db.migrate import run_migrations
from app.db.session import Base, engine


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
        assert conn.execute(text("select version_num from alembic_version")).scalar() == "0005"


def test_upgrades_never_delete_data_on_sqlite():
    """SQLite can only change some things by rebuilding a table (copy, drop, rename). With foreign keys on,
    dropping `users` cascades to every business. Migrations must keep all rows, whatever they do."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import event

    from app.db.migrate import ALEMBIC_INI

    old = create_engine(f"sqlite:///{tempfile.mkdtemp()}/fk.db")
    event.listen(old, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))  # as app.db does
    cfg = Config(str(ALEMBIC_INI))
    with old.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0003")
        _insert(conn, "users", id=1, name="O", email="o@x.com")
        _insert(conn, "businesses", id=1, owner_id=1, name="Kept")
        _insert(conn, "memberships", user_id=1, business_id=1, role="owner")
    run_migrations(old)
    with old.connect() as conn:
        assert conn.execute(text("select name from businesses")).scalars().all() == ["Kept"]
        assert conn.execute(text("select count(*) from memberships")).scalar() == 1
        assert conn.execute(text("pragma foreign_keys")).scalar() == 1  # switched back on afterwards


def _insert(conn, table, **values):
    """Insert a row, filling any other required column with a plain value of its type."""
    for col in inspect(conn).get_columns(table):
        if col["name"] in values or col["nullable"] or col.get("default") is not None or col.get("primary_key"):
            continue
        kind = str(col["type"]).upper()
        numeric = any(k in kind for k in ("INT", "BOOL", "NUM", "FLOAT"))
        values[col["name"]] = 1 if numeric else "2026-01-01" if "DATE" in kind else "x"
    names = ", ".join(values)
    conn.execute(text(f"insert into {table} ({names}) values ({', '.join(':' + c for c in values)})"), values)
