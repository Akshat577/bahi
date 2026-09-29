from alembic import context

from app.db import models  # noqa: F401  (registers every table on Base.metadata)
from app.db.session import Base, engine, is_sqlite

target_metadata = Base.metadata


def run_migrations_online() -> None:
    connection = context.config.attributes.get("connection")
    if connection is not None:  # called from app/migrate.py with an open connection
        _run(connection)
        return
    with engine.connect() as connection:
        _run(connection)


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=is_sqlite,  # SQLite can't ALTER most things; batch mode rebuilds the table instead
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline migrations aren't used; run against a database.")
run_migrations_online()
