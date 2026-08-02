"""RAG knowledge middleware on PostgreSQL + pgvector.

The grounding layer between raw sources (job postings, company pages, news)
and the LLM chains:

  fetch_page_text  -> clean text from a URL (stdlib HTML parsing, no deps)
  chunk_text       -> paragraph-aware chunks sized for retrieval
  ingest_pages     -> chunk + embed + upsert into company_docs
  retrieve         -> hybrid search: pgvector cosine + Postgres full-text,
                      merged and deduped, each hit carrying its source URL
  get_brief/store_brief -> distilled company briefs cached with a TTL so
                      research is reused across sessions and users

Embeddings come from the Gemini embeddings endpoint (its quota is separate
from text generation). Every path here is fail-soft: no Postgres, no
embedding quota, or no network just degrades retrieval - chunks without
embeddings are still found by full-text search, and callers get [] / None
instead of exceptions.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from typing import Any

from app.core.config import settings
from app.core.observability import annotate_current_span, trace_workflow

logger = logging.getLogger(__name__)

EMBED_DIM = 768
_CHUNK_CHARS = 1200
_CHUNK_OVERLAP = 200
_PAGE_TIMEOUT = 8
_MAX_PAGE_CHARS = 20000

_pool = None
_available: bool | None = None


# --- connection ---------------------------------------------------------------


def _get_pool():
    """Lazy connection pool. Returns None when the store is unavailable."""
    global _pool, _available
    if _available is False:
        return None
    if _pool is not None:
        return _pool
    if not settings.vector_database_url:
        _available = False
        return None
    try:
        from psycopg_pool import ConnectionPool

        _pool = ConnectionPool(
            settings.vector_database_url,
            min_size=0,
            max_size=4,
            open=True,
            timeout=5,
            kwargs={"autocommit": True},
        )
        _ensure_schema(_pool)
        _available = True
        return _pool
    except Exception:
        logger.warning("Knowledge store unavailable; continuing without RAG.", exc_info=True)
        _available = False
        return None


def available() -> bool:
    return _get_pool() is not None


def reset() -> None:
    """Close the cached pool and reset the availability probe."""
    global _pool, _available
    if _pool is not None:
        try:
            _pool.close()
        except Exception:
            pass
    _pool = None
    _available = None


def _ensure_schema(pool) -> None:
    with pool.connection() as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS company_docs (
                id BIGSERIAL PRIMARY KEY,
                company_key TEXT NOT NULL,
                source_url TEXT NOT NULL,
                title TEXT DEFAULT '',
                chunk_index INT NOT NULL DEFAULT 0,
                chunk TEXT NOT NULL,
                embedding vector({EMBED_DIM}),
                tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', chunk)) STORED,
                fetched_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS company_docs_company_idx ON company_docs (company_key)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS company_docs_tsv_idx ON company_docs USING GIN (tsv)"
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS company_briefs (
                company_key TEXT PRIMARY KEY,
                brief JSONB NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )


# --- page fetching ------------------------------------------------------------


class _TextExtractor(HTMLParser):
    """Visible-text extractor: skips script/style/nav chrome, keeps blocks."""

    _SKIP = {"script", "style", "noscript", "svg", "header", "footer", "nav", "form"}
    _BLOCK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "tr", "section", "article"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip_depth and data.strip():
            self.parts.append(data)


@trace_workflow("fetch-page-text", as_type="tool")
def fetch_page_text(url: str) -> str:
    """Clean visible text from a web page ('' on any failure)."""
    if not url or not url.startswith(("http://", "https://")):
        return ""
    try:
        import requests

        response = requests.get(
            url,
            timeout=_PAGE_TIMEOUT,
            headers={"User-Agent": "Mozilla/5.0 (job-placement-agent research)"},
        )
        response.raise_for_status()
        if "html" not in (response.headers.get("content-type") or "html"):
            return ""
        extractor = _TextExtractor()
        extractor.feed(response.text)
        text = re.sub(r"[ \t]+", " ", "".join(extractor.parts))
        text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
        annotate_current_span(metadata={"url": url, "chars": len(text)})
        return text[:_MAX_PAGE_CHARS]
    except Exception:
        logger.warning("Page fetch failed for %s", url, exc_info=True)
        return ""


# --- chunking + embeddings ----------------------------------------------------


def chunk_text(text: str) -> list[str]:
    """Paragraph-aware chunks around _CHUNK_CHARS with a small overlap."""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= _CHUNK_CHARS:
        return [text]

    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(current) + len(paragraph) + 2 <= _CHUNK_CHARS:
            current = f"{current}\n\n{paragraph}" if current else paragraph
            continue
        if current:
            chunks.append(current)
            current = current[-_CHUNK_OVERLAP:] + "\n\n" + paragraph
        else:
            current = paragraph
        # A single huge paragraph: hard-split it.
        while len(current) > _CHUNK_CHARS:
            chunks.append(current[:_CHUNK_CHARS])
            current = current[_CHUNK_CHARS - _CHUNK_OVERLAP :]
    if current.strip():
        chunks.append(current.strip())
    return chunks


@trace_workflow("embed-texts", as_type="tool")
def embed_texts(texts: list[str]) -> list[list[float] | None]:
    """Gemini embeddings (separate quota from generation). One None per text
    on failure so callers can still store chunks for full-text search."""
    if not texts:
        return []
    if not settings.gemini_api_key:
        return [None] * len(texts)
    try:
        import requests

        response = requests.post(
            f"{settings.gemini_base_url.rstrip('/')}/embeddings",
            headers={"Authorization": f"Bearer {settings.gemini_api_key}"},
            json={
                "model": settings.gemini_embed_model,
                "input": [text[:6000] for text in texts],
                "dimensions": EMBED_DIM,
            },
            timeout=20,
        )
        response.raise_for_status()
        rows = response.json().get("data") or []
        vectors: list[list[float] | None] = [None] * len(texts)
        for row in rows:
            index = row.get("index", 0)
            if 0 <= index < len(vectors):
                vectors[index] = row.get("embedding")
        annotate_current_span(metadata={"texts": len(texts), "embedded": sum(v is not None for v in vectors)})
        return vectors
    except Exception:
        logger.warning("Embedding request failed; storing chunks unembedded.", exc_info=True)
        return [None] * len(texts)


# --- ingestion ----------------------------------------------------------------


def ingest_pages(company_key: str, pages: list[dict[str, str]]) -> int:
    """Chunk + embed + store pages: [{url, title, text}]. Re-ingesting a URL
    replaces its previous chunks. Returns the number of chunks stored."""
    pool = _get_pool()
    if pool is None or not company_key:
        return 0

    stored = 0
    for page in pages:
        url = page.get("url") or ""
        text = page.get("text") or ""
        chunks = chunk_text(text)
        if not url or not chunks:
            continue
        vectors = embed_texts(chunks)
        try:
            with pool.connection() as conn:
                conn.execute(
                    "DELETE FROM company_docs WHERE company_key = %s AND source_url = %s",
                    (company_key, url),
                )
                for index, (chunk, vector) in enumerate(zip(chunks, vectors)):
                    conn.execute(
                        """
                        INSERT INTO company_docs
                            (company_key, source_url, title, chunk_index, chunk, embedding)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            company_key,
                            url,
                            page.get("title") or "",
                            index,
                            chunk,
                            json.dumps(vector) if vector else None,
                        ),
                    )
                    stored += 1
        except Exception:
            logger.warning("Ingest failed for %s (%s)", company_key, url, exc_info=True)
    return stored


# --- retrieval ----------------------------------------------------------------


def retrieve(company_key: str, query: str, k: int = 6) -> list[dict[str, Any]]:
    """Hybrid retrieval scoped to one company: vector similarity + full-text,
    merged (vector hits first), deduped by chunk id.

    Returns [{chunk, source_url, title, score}].
    """
    pool = _get_pool()
    if pool is None or not company_key or not (query or "").strip():
        return []

    hits: dict[int, dict[str, Any]] = {}
    try:
        query_vector = embed_texts([query])[0]
        with pool.connection() as conn:
            if query_vector is not None:
                rows = conn.execute(
                    """
                    SELECT id, chunk, source_url, title,
                           1 - (embedding <=> %s::vector) AS score
                    FROM company_docs
                    WHERE company_key = %s AND embedding IS NOT NULL
                    ORDER BY embedding <=> %s::vector
                    LIMIT %s
                    """,
                    (json.dumps(query_vector), company_key, json.dumps(query_vector), k),
                ).fetchall()
                for row in rows:
                    hits[row[0]] = {
                        "chunk": row[1],
                        "source_url": row[2],
                        "title": row[3],
                        "score": float(row[4]),
                    }
            rows = conn.execute(
                """
                SELECT id, chunk, source_url, title,
                       ts_rank(tsv, websearch_to_tsquery('english', %s)) AS score
                FROM company_docs
                WHERE company_key = %s AND tsv @@ websearch_to_tsquery('english', %s)
                ORDER BY score DESC
                LIMIT %s
                """,
                (query, company_key, query, k),
            ).fetchall()
            for row in rows:
                hits.setdefault(
                    row[0],
                    {
                        "chunk": row[1],
                        "source_url": row[2],
                        "title": row[3],
                        "score": float(row[4]),
                    },
                )
    except Exception:
        logger.warning("Retrieval failed for %s", company_key, exc_info=True)
        return []

    return list(hits.values())[:k]


# --- distilled brief cache ----------------------------------------------------


def get_brief(company_key: str) -> dict[str, Any] | None:
    """Cached company brief, or None when missing/stale."""
    pool = _get_pool()
    if pool is None or not company_key:
        return None
    try:
        with pool.connection() as conn:
            row = conn.execute(
                "SELECT brief, updated_at FROM company_briefs WHERE company_key = %s",
                (company_key,),
            ).fetchone()
        if row is None:
            return None
        brief, updated_at = row
        ttl = timedelta(days=settings.company_brief_ttl_days)
        if updated_at and datetime.now(timezone.utc) - updated_at > ttl:
            return None
        return brief if isinstance(brief, dict) else None
    except Exception:
        logger.warning("Brief lookup failed for %s", company_key, exc_info=True)
        return None


def store_brief(company_key: str, brief: dict[str, Any]) -> None:
    pool = _get_pool()
    if pool is None or not company_key:
        return
    try:
        with pool.connection() as conn:
            conn.execute(
                """
                INSERT INTO company_briefs (company_key, brief, updated_at)
                VALUES (%s, %s, now())
                ON CONFLICT (company_key)
                DO UPDATE SET brief = EXCLUDED.brief, updated_at = now()
                """,
                (company_key, json.dumps(brief)),
            )
    except Exception:
        logger.warning("Brief store failed for %s", company_key, exc_info=True)
