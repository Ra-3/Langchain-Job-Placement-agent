"""SQLAlchemy engine/session management.

SQLite by default (one local file, nothing leaves the machine); the engine is
built lazily from ``settings.database_url`` so switching to PostgreSQL later
is a connection-string change only. Tests point ``database_url`` at a temp
file and call :func:`reset` to get a fresh database per test.
"""

from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


_engine = None
_session_factory: sessionmaker | None = None
_lock = Lock()


def _build_engine():
    url = settings.database_url
    connect_args = {}
    if url.startswith("sqlite"):
        # FastAPI handlers run across threads; SQLite connections must allow it.
        connect_args["check_same_thread"] = False
        # Make sure the parent directory for a file-based database exists.
        path_part = url.split("///", 1)[-1]
        if path_part and path_part != ":memory:":
            Path(path_part).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(url, connect_args=connect_args, future=True)


def init_db() -> None:
    """Build the engine (if needed) and create any missing tables."""
    global _engine, _session_factory
    with _lock:
        if _engine is None:
            _engine = _build_engine()
            _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)
        # Imported here so model classes are registered before create_all.
        from app.db import models  # noqa: F401

        Base.metadata.create_all(_engine)


def reset() -> None:
    """Dispose the engine so the next use rebuilds it from current settings."""
    global _engine, _session_factory
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _session_factory = None


@contextmanager
def session_scope() -> Session:
    """Transactional session: commits on success, rolls back on error."""
    if _session_factory is None:
        init_db()
    session = _session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
