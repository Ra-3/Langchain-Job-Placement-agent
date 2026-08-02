import os

from dotenv import load_dotenv

load_dotenv()

DEFAULT_DATABASE_URL = "postgresql+psycopg://localhost:5432/jobagent_knowledge"


def _as_sqlalchemy_url(url: str) -> str:
    """Use the installed psycopg 3 driver for PostgreSQL SQLAlchemy URLs."""
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _as_psycopg_url(url: str) -> str:
    """Convert SQLAlchemy's explicit psycopg driver URL into a DSN accepted
    by psycopg_pool."""
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


class Settings:
    def __init__(self) -> None:
        # One local PostgreSQL database is the source of truth for profiles,
        # sessions, applications, and the pgvector knowledge store.
        self.database_url = _as_sqlalchemy_url(
            os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
        )
        if not self.database_url.startswith("postgresql+psycopg://"):
            raise RuntimeError(
                "DATABASE_URL must use local PostgreSQL via "
                "'postgresql+psycopg://'. SQLite is supported only by the "
                "isolated test fixture and legacy migration importer."
            )
        self.scheduler_enabled = os.getenv("JOB_SCHEDULER_ENABLED", "1") not in ("0", "false", "False")
        self.openai_api_key = os.getenv("OPENAI_API_KEY")
        self.gemini_api_key = os.getenv("GEMINI_API_KEY")
        self.gemini_model_name = os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash")
        self.gemini_base_url = os.getenv(
            "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
        )
        self.groq_api_key = os.getenv("GROQ_API_KEY")
        # Qwen on Groq: hybrid reasoning + strong text generation; the
        # LangChain layer hides its thinking traces from parsers and users.
        self.groq_model_name = os.getenv("GROQ_MODEL_NAME", "qwen/qwen3.6-27b")
        self.groq_base_url = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")
        self.serpapi_api_key = os.getenv("SERPAPI_API_KEY")
        # RAG shares DATABASE_URL so relational and vector data have one local
        # lifecycle, including backup and privacy deletion.
        self.vector_database_url = _as_psycopg_url(self.database_url)
        self.gemini_embed_model = os.getenv("GEMINI_EMBED_MODEL", "gemini-embedding-2")
        self.company_brief_ttl_days = int(os.getenv("COMPANY_BRIEF_TTL_DAYS", "7"))
        # Optional extra job portals. LinkedIn and Naukri have no public
        # job-search APIs; JSearch (RapidAPI) aggregates LinkedIn/Indeed/
        # Glassdoor postings and Adzuna has its own public API with Indian
        # coverage. Google Jobs (SerpAPI) already indexes LinkedIn and Naukri
        # postings - the per-result portal is surfaced as JobPosting.source.
        self.jsearch_api_key = os.getenv("JSEARCH_API_KEY")
        self.adzuna_app_id = os.getenv("ADZUNA_APP_ID")
        self.adzuna_app_key = os.getenv("ADZUNA_APP_KEY")
        self.langfuse_public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
        self.langfuse_secret_key = os.getenv("LANGFUSE_SECRET_KEY")
        self.langfuse_base_url = os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com")
        self.auth0_domain = os.getenv("AUTH0_DOMAIN")
        self.auth0_audience = os.getenv("AUTH0_AUDIENCE")

    @property
    def auth0_enabled(self) -> bool:
        return bool(self.auth0_domain and self.auth0_audience)

    @property
    def langfuse_enabled(self) -> bool:
        return bool(self.langfuse_public_key and self.langfuse_secret_key)


settings = Settings()
