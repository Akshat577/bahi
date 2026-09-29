"""Copy every row from one Bahi database to another, e.g. local SQLite to Neon PostgreSQL.

    .venv/bin/python scripts/copy_database.py sqlite:///./bahi.db "postgresql://user:pass@host/db?sslmode=require"

The target is created through the migrations and must be empty. Nothing is written to the source.
Row counts are compared at the end; any mismatch is reported and the exit code is non-zero.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # run as a file, the backend package isn't on the path

from sqlalchemy import create_engine, func, inspect, select, text  # noqa: E402

from app.db import models  # noqa: F401  (registers the tables)
from app.db.migrate import run_migrations  # noqa: E402
from app.db.session import Base, normalise_url  # noqa: E402

BATCH = 1000


def _self_refs(table) -> list[str]:
    """Columns pointing at the same table (an invoice's converted_to / against). Filled in a second pass."""
    return [fk.parent.name for fk in table.foreign_keys if fk.column.table is table]


def copy(src_url: str, dst_url: str) -> bool:
    src = create_engine(normalise_url(src_url))
    dst = create_engine(normalise_url(dst_url))
    run_migrations(dst)
    with dst.connect() as conn:
        if conn.execute(select(func.count()).select_from(Base.metadata.tables["users"])).scalar():
            print("The target database already has data. Copy into an empty database.")
            return False

    tables = [t for t in Base.metadata.sorted_tables if inspect(src).has_table(t.name)]
    with src.connect() as s, dst.begin() as d:
        for table in tables:
            later = _self_refs(table)
            rows = [dict(r._mapping) for r in s.execute(select(table))]
            for start in range(0, len(rows), BATCH):
                chunk = [{**r, **{c: None for c in later}} for r in rows[start : start + BATCH]]
                d.execute(table.insert(), chunk)
            for r in rows:  # now every row exists, so self-references can be set
                if any(r.get(c) is not None for c in later):
                    d.execute(table.update().where(table.c.id == r["id"]).values({c: r[c] for c in later}))
            print(f"  {table.name:<18} {len(rows):>7} rows")
        if dst.dialect.name == "postgresql":  # next new row must not reuse a copied id
            for table in tables:
                if "id" in table.c and isinstance(table.c.id.type, type(Base.metadata.tables["users"].c.id.type)):
                    d.execute(
                        text(
                            f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                            f"COALESCE((SELECT MAX(id) FROM {table.name}), 0) + 1, false)"
                        )
                    )

    ok = True
    with src.connect() as s, dst.connect() as d:
        for table in tables:
            a = s.execute(select(func.count()).select_from(table)).scalar()
            b = d.execute(select(func.count()).select_from(table)).scalar()
            if a != b:
                ok = False
                print(f"  MISMATCH {table.name}: {a} in source, {b} in target")
    print("Copied and verified." if ok else "Copy finished with mismatches (see above).")
    return ok


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(0 if copy(sys.argv[1], sys.argv[2]) else 1)
