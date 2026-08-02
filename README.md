# Personalized Job Placement Agent

An AI-powered career assistant with a conversational interface: it discovers live job openings, analyzes resumes against real job requirements, surfaces skill gaps with actionable suggestions, and drafts tailored cover letters — all in one session-aware workflow.

Built with **FastAPI + LangChain (LCEL)** on the backend, **React + Vite** on the frontend, **Auth0** for authentication, **SerpAPI (Google Jobs)** for live listings, and **Langfuse** for end-to-end observability.

---

## Features

- **Conversational agent** — one chat box routes intent to Job Search, Resume Analysis, or Cover Letter chains (LLM intent classification with a deterministic fallback).
- **Live job discovery** — 10 real Google Jobs listings per search with title, company, location, summary, posting link, and a personalized match score (35–98) computed from role fit, location fit, and resume-skill overlap.
- **Resume analysis** — paste text or upload **PDF/DOCX/TXT/MD**; skills are extracted, compared against viewed jobs, and gaps returned with improvement suggestions. A Markdown report is downloadable from the UI.
- **Cover letter generation** — tailored to the selected job and stored resume, with tone control.
- **Three persistent memory levels in local PostgreSQL** — a permanent profile (contact details, skills, preferred roles/locations, salary expectations — auto-fed by resume analysis), session memory that survives backend restarts, and per-application memory.
- **Application tracker** — Kanban pipeline (Discovered → Saved → Preparing → Applied → Interview → Offer → Rejected). Saving a job snapshots the posting (listings disappear), deduplicates by company/title/location/URL, and moving to *Applied* stamps the date and auto-creates a follow-up reminder.
- **Per-job workspace** — every application carries its own evidence-based match table, cover letter, interview prep, company research brief, follow-up email, recruiter details, and notes.
- **Evidence-based matching** — requirement → resume evidence → strong/partial/gap for every posting requirement, with a confidence level and a plain-language explanation. No resume, no invented score.
- **Resume versions** — one master resume plus named variants. Tailoring proposes a diff against the master and requires your approval before anything is saved; the prompt (and the offline fallback) never invent experience.
- **Scheduled searches + daily digest** — saved search profiles run on an interval via a local scheduler; only genuinely new, deduplicated jobs land in the digest, from which one click promotes a job into the tracker.
- **Interview preparation** — likely technical/behavioral questions from the actual job description, questions to ask, and STAR stories built from a reusable achievement library.
- **Reminders + calendar export** — follow-up reminders with due dates; each exports as a standard `.ics` event so no calendar API access is ever granted.
- **Privacy first** — application and pgvector data share one local PostgreSQL database; optional PII masking strips emails/phones/links/your name from resume text before any LLM call; a data inventory page and a transactional "delete all my data" switch.
- **Provider failover** — Gemini is primary; requests transparently retry on Groq when Gemini fails (e.g. free-tier quota); deterministic fallbacks keep every endpoint functional with no LLM at all.
- **Observability** — every request is a Langfuse trace with session/user attribution, nested LCEL generations (model + token usage), and the SerpAPI call as a tool span.
- **Auth0** — SPA login on the frontend; mandatory JWT validation (JWKS, RS256) on every protected backend endpoint.

## Architecture

![Architecture flow](diagram_architecture.png)

Request path: React UI → Auth0 JWT → FastAPI (`/api/*`, Pydantic validation) → intent routing → LCEL chain (`prompt | ChatOpenAI | parser`, Gemini→Groq failover) and/or SerpAPI tool call → session memory update → structured response. Every hop is traced to Langfuse.

All LLM prompt templates live in [`app/prompts.py`](app/prompts.py) — tune the prompts there without touching chain logic.

Pass/fail decision gates for each workflow:

![Pass and fail gates](diagram_passfail.png)

## Setup

### 1. Backend

```bash
brew install postgresql@15 pgvector
brew services start postgresql@15
createdb jobagent_knowledge                 # safe to skip when it already exists
psql -d jobagent_knowledge -c 'CREATE EXTENSION IF NOT EXISTS vector;'

python3 -m pip install -r requirements.txt
python3 run_server.py           # serves http://127.0.0.1:8000 (API under /api)
```

### 2. Frontend (dev mode)

```bash
npm install
npm run dev                     # serves http://127.0.0.1:5173
```

`npm run build` produces `dist/`, which the FastAPI server serves at `http://127.0.0.1:8000/` — so for a single-process deployment the backend alone is enough.

### 3. Environment

Copy `.env.example` to `.env`:

```bash
DATABASE_URL=postgresql+psycopg://localhost:5432/jobagent_knowledge

GEMINI_API_KEY=your-google-ai-studio-key
GEMINI_MODEL_NAME=gemini-2.5-flash
GEMINI_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/

GROQ_API_KEY=your-groq-api-key                # optional failover provider
GROQ_MODEL_NAME=qwen/qwen3.6-27b              # Qwen: reasoning + strong generation
GROQ_BASE_URL=https://api.groq.com/openai/v1

SERPAPI_API_KEY=your-serpapi-key              # enables live Google Jobs results
                                              # (indexes LinkedIn, Naukri, Indeed & more;
                                              # the source portal shows on each job card)

# RAG shares DATABASE_URL. Company pages are chunked and embedded beside the
# application tables; distilled company briefs are cached with a TTL.
GEMINI_EMBED_MODEL=gemini-embedding-2         # embeddings quota is separate from generation
COMPANY_BRIEF_TTL_DAYS=7

# Optional extra job portals - merged and deduped with Google Jobs results.
# Note: LinkedIn and Naukri have no public job-search APIs; JSearch (RapidAPI)
# aggregates LinkedIn/Indeed/Glassdoor postings, Adzuna is a public API.
JSEARCH_API_KEY=your-rapidapi-key             # https://rapidapi.com/letscrape-6bRBa3QguO5/api/jsearch
ADZUNA_APP_ID=your-adzuna-app-id              # https://developer.adzuna.com/
ADZUNA_APP_KEY=your-adzuna-app-key

LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_BASE_URL=https://cloud.langfuse.com  # or your region / self-hosted URL

AUTH0_DOMAIN=your-tenant.us.auth0.com
AUTH0_AUDIENCE=https://api.your-identifier
VITE_AUTH0_DOMAIN=your-tenant.us.auth0.com
VITE_AUTH0_CLIENT_ID=your-spa-client-id
VITE_AUTH0_AUDIENCE=https://api.your-identifier

VITE_API_BASE_URL=http://127.0.0.1:8000/api
```

Notes:
- **Auth0**: create a Single Page Application and an API. Add `http://127.0.0.1:5173` (and `:8000`) to Allowed Callback URLs, Logout URLs, and Web Origins. No client secret is needed — the SPA uses public PKCE flow and the backend validates JWTs against the tenant JWKS. When `AUTH0_DOMAIN`/`AUTH0_AUDIENCE` are unset, auth stays disabled for local development.
- **SerpAPI**: without a key, job search returns a friendly no-results fallback; everything else keeps working.
- **Langfuse**: tracing activates when both keys are set; observations flush on shutdown.
- **Persistence**: `DATABASE_URL` defaults to the local `jobagent_knowledge` PostgreSQL database. The same database holds profiles, sessions, applications, and pgvector company research, so backup and deletion have one boundary.
- **Scheduler**: saved searches run in-process while the backend is up (checks every 15 minutes for due searches). Set `JOB_SCHEDULER_ENABLED=0` to turn it off.

### Migrating an existing SQLite workspace

Stop the backend first and activate the project virtual environment. Back up
both stores before importing:

```bash
cp data/jobagent.db data/jobagent.before-postgres.db
pg_dump -d jobagent_knowledge -Fc -f data/jobagent_knowledge.before-migration.dump

python3 scripts/migrate_sqlite_to_postgres.py --dry-run
python3 scripts/migrate_sqlite_to_postgres.py
```

The importer refuses a non-empty PostgreSQL application schema, copies rows in
foreign-key order, resets sequences, and verifies per-table counts. Existing
`company_docs` and `company_briefs` pgvector rows are preserved, and the legacy
`data/jobagent.db` file is never modified or deleted.

## Sample Workflows

**Route 1 — Job search**
> "Find Python backend developer jobs in Bangalore, I have 3 years experience."

Chat → intent `job_search` → SerpAPI Google Jobs → 10 formatted cards with match scores → role/city/experience stored in memory.

**Route 2 — Resume analysis**
> Upload `resume.pdf` (or paste text) → skills extracted → compared against the jobs you viewed → gaps + improvement suggestions → downloadable report.

**Route 3 — Cover letter**
> Select a job card → "Cover Letter" → tailored draft using the job description and stored resume, ready to copy.

Failure paths are first-class: missing details prompt for input, provider outages fall back Gemini→Groq→deterministic copy, invalid tokens get 401s with specific reasons, and a scenario tester in the UI exercises each pass/fail case.

## API Endpoints

All endpoints are prefixed with `/api`. Protected endpoints require `Authorization: Bearer <Auth0 JWT>` once Auth0 is configured.

| Method | Endpoint | Auth | Purpose |
|---|---|---|---|
| `POST` | `/chat` | ✅ | Route a message to the Job Search, Resume Analysis, or Cover Letter chain |
| `POST` | `/jobs/search` | ✅ | Fetch live listings for a role/location; returns scored job cards |
| `POST` | `/resume/upload` | ✅ | Multipart PDF/DOCX/TXT/MD upload; extracts resume text into session memory |
| `POST` | `/resume/analyze` | ✅ | Extract skills, compare against viewed jobs, return gaps + suggestions |
| `POST` | `/cover-letter/generate` | ✅ | Generate a tailored cover letter from the selected job + resume |
| `GET` | `/sessions/{sessionId}/memory` | ✅ | Inspect short-term session memory |
| `GET` | `/auth/session` | ✅ | Validate the bearer token and return the subject |
| `GET` | `/health` | — | Backend readiness probe |
| `GET/PUT` | `/profile` | ✅ | Permanent career profile (auto-fed by resume analysis) |
| `GET/POST/PATCH/DELETE` | `/resumes`, `/resumes/{id}`, `/resumes/master` | ✅ | Master resume + approved variants |
| `POST` | `/resumes/tailor` | ✅ | Propose a tailored resume (diff + approval required) |
| `GET/POST/PATCH/DELETE` | `/applications`, `/applications/{id}` | ✅ | Application tracker (Kanban board at `/applications/board`) |
| `POST` | `/applications/{id}/generate` | ✅ | Workspace assets: `match`, `cover_letter`, `interview`, `research`, `followup` |
| `GET/POST/PATCH/DELETE` | `/searches`, `/searches/{id}` (+`/run`) | ✅ | Saved search profiles for the scheduler |
| `GET/POST` | `/digest`, `/digest/{id}/save`, `/digest/{id}/review` | ✅ | New-jobs digest (deduplicated) |
| `GET/POST/PATCH/DELETE` | `/reminders`, `/reminders/{id}` (+`/ics`) | ✅ | Reminders with `.ics` calendar export |
| `GET/POST/PATCH/DELETE` | `/achievements`, `/achievements/{id}` | ✅ | Achievement library for STAR stories |
| `GET/PUT/DELETE` | `/privacy`, `/privacy/settings`, `/privacy/data` | ✅ | Privacy settings, data inventory, delete-all |

## Observability (Langfuse)

Every agent run produces a trace named after its workflow (`agent-chat`, `job-search`, `resume-analysis`, `resume-upload`, `cover-letter-generation`) carrying:

- `session_id` (groups conversations in the Sessions view) and `user_id` (Auth0 subject)
- Concise trace input/output (roles, locations, statuses — never raw resume bodies or file bytes)
- Nested LCEL **generations** with model name and token usage (cost tracking works out of the box); provider failover is visible as a failed Gemini generation followed by a Groq success
- The SerpAPI request as a **tool** span with query and result count, marked `ERROR` on failure

**Screenshot for submission:** open your Langfuse project → Tracing → Traces, open an `agent-chat` trace, and save the view as `docs/langfuse-trace.png` — it will render below.

![Langfuse trace](docs/langfuse-trace.png)

## Authentication

The React app logs in via `@auth0/auth0-react` (redirect flow, silent token refresh, consent-popup fallback). The backend dependency `require_auth` validates every JWT: RS256 signature against the tenant JWKS (cached), issuer, audience, and expiry — returning specific 401 reasons for expired, mismatched, or malformed tokens.

## Testing

```bash
python3 -m pytest -q
```

The suite covers chat routing and memory, job search, resume analysis, PDF/DOCX/TXT upload (including unsupported and corrupt files), cover letters, and LLM provider failover (via LangChain fake chat models). Tests run offline: Auth0 and Langfuse are disabled by fixtures in `tests/conftest.py`.

---

Powered by Rahul :)
