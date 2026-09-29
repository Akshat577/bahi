from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings


def normalise_url(url: str) -> str:
    """Accept the URLs hosts hand out and point them at the psycopg 3 driver.

    Render and Heroku write postgres://, Neon writes postgresql://; SQLAlchemy needs postgresql+psycopg://.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


URL = normalise_url(settings.DATABASE_URL)
is_sqlite = URL.startswith("sqlite")

if is_sqlite:
    engine = create_engine(URL, connect_args={"check_same_thread": False})

    # SQLite ignores foreign keys unless asked, which would silently break ON DELETE rules.
    @event.listens_for(engine, "connect")
    def _fk_on(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
else:
    # Serverless Postgres (Neon) suspends when idle and drops connections: test each one before use,
    # and recycle before the server's idle timeout. Small pool: free tiers cap connections.
    engine = create_engine(URL, pool_pre_ping=True, pool_recycle=280, pool_size=5, max_overflow=5)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
