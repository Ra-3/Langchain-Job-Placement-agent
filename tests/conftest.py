import pytest

from app.core.config import settings


@pytest.fixture(autouse=True)
def isolate_database(monkeypatch, tmp_path):
    """Point persistence at a fresh temp SQLite file per test and keep the
    saved-search scheduler off so nothing runs in the background."""
    from app.db import database

    monkeypatch.setattr(settings, "database_url", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setattr(settings, "scheduler_enabled", False)
    database.reset()
    yield
    database.reset()


@pytest.fixture(autouse=True)
def disable_auth0(monkeypatch):
    """Tests exercise endpoints without bearer tokens, so run with auth disabled
    even when AUTH0_DOMAIN/AUTH0_AUDIENCE are set in the local .env."""
    monkeypatch.setattr(settings, "auth0_domain", None)
    monkeypatch.setattr(settings, "auth0_audience", None)


@pytest.fixture(autouse=True)
def disable_langfuse(monkeypatch):
    """Keep tests deterministic and offline: use the plain OpenAI client instead
    of the Langfuse drop-in, and avoid exporting test traces to the real project."""
    monkeypatch.setattr(settings, "langfuse_public_key", None)
    monkeypatch.setattr(settings, "langfuse_secret_key", None)


@pytest.fixture(autouse=True)
def disable_knowledge_store(monkeypatch):
    """Keep tests deterministic and offline: no pgvector store, no page
    fetches, no embedding calls."""
    from app.services import knowledge_service

    monkeypatch.setattr(settings, "vector_database_url", None)
    knowledge_service.reset()
    yield
    knowledge_service.reset()


@pytest.fixture(autouse=True)
def isolate_agent_state(monkeypatch):
    """Reset shared module state between tests so the injected job catalog and
    per-session memory from one test never leak into the next."""
    from app.services import agent_service

    agent_service.SESSION_MEMORY.clear()
    agent_service.JOB_CATALOG[:] = []
    # Disable the live providers by default; the sample-data fallback then makes
    # searches deterministic. Tests that need the true 'no results' path can
    # re-enable and mock SerpAPI explicitly.
    monkeypatch.setattr(settings, "serpapi_api_key", None)
    monkeypatch.setattr(settings, "jsearch_api_key", None)
    monkeypatch.setattr(settings, "adzuna_app_id", None)
    monkeypatch.setattr(settings, "adzuna_app_key", None)
    yield
    agent_service.SESSION_MEMORY.clear()
    agent_service.JOB_CATALOG[:] = []
