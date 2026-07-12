from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pathlib import Path
from app.api.routes import api_router
from app.core.config import settings
from app.core.observability import flush_langfuse
from app.db.database import init_db
from app.services.search_scheduler import start_scheduler, stop_scheduler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Startup: create the local database (SQLite by default) and start the
    # saved-search scheduler.
    init_db()
    if settings.scheduler_enabled:
        start_scheduler()
    yield
    # Shutdown: stop the scheduler and flush any queued Langfuse observations.
    stop_scheduler()
    flush_langfuse()


app = FastAPI(
    title="Job Agent",
    version="0.1.0",
    description="FastAPI backend for a conversational career assistant.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api")

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"
DIST_DIR = BASE_DIR / "dist"

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

if DIST_DIR.exists():
    app.mount("/assets", StaticFiles(directory=str(DIST_DIR / "assets")), name="assets")


@app.get("/", tags=["Health"])
async def root():
    index_path = DIST_DIR / "index.html" if (DIST_DIR / "index.html").exists() else TEMPLATES_DIR / "index.html"
    html_content = index_path.read_text(encoding="utf-8")
    return HTMLResponse(content=html_content)
