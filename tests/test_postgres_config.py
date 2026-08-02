import pytest

from app.core.config import (
    DEFAULT_DATABASE_URL,
    Settings,
)


def test_postgres_is_the_runtime_default(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    configured = Settings()

    assert configured.database_url == DEFAULT_DATABASE_URL
    assert configured.vector_database_url == (
        "postgresql://localhost:5432/jobagent_knowledge"
    )


def test_plain_postgres_url_uses_installed_psycopg_driver(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://db.local:5433/career")

    configured = Settings()

    assert configured.database_url == (
        "postgresql+psycopg://db.local:5433/career"
    )
    assert configured.vector_database_url == "postgresql://db.local:5433/career"


def test_sqlite_runtime_url_is_rejected(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///data/jobagent.db")

    with pytest.raises(RuntimeError, match="SQLite is supported only"):
        Settings()
