"""Database engine and the per-request session dependency."""

import os

from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, create_engine

_engine = None


def database_url() -> str:
    """Read DATABASE_URL and point SQLAlchemy at the psycopg (v3) driver."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def get_engine():
    """Create the engine on first use, so the app can start without a database (for /health)."""
    global _engine
    if _engine is None:
        # NullPool: serverless functions shouldn't keep idle connections open;
        # Neon's pooled connection string does the pooling for us.
        _engine = create_engine(database_url(), poolclass=NullPool)
    return _engine


def create_tables():
    """Create every table defined by a SQLModel class (safe to run again)."""
    import models  # noqa: F401  (registers the table classes)

    SQLModel.metadata.create_all(get_engine())


def get_session():
    """Dependency that gives each request its own database session."""
    with Session(get_engine()) as session:
        yield session
