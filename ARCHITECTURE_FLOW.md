# Personalized Job Placement Agent — Working Flow & Architecture

> A single reference that explains **how the whole system works**, end to end, so anyone (developer, reviewer, or evaluator) can understand what we are building and how each piece fits together.

---

## 1. High-Level Overview

The Job Placement Agent is a conversational AI assistant. A user chats with it, and behind each message the system:

1. Authenticates the request (JWT).
2. Understands the user's **intent** (what they want).
3. Routes to the correct **workflow chain** (job search, resume analysis, or cover letter).
4. Uses **tools** (external job APIs) and the **LLM** (Gemini) to do the work.
5. Reads and writes **short-term memory** so the user never repeats themselves.
6. Traces everything in **Langfuse** for observability.
7. Returns a clean, validated response.

The intelligence comes from the LLM **choosing the route dynamically** instead of the user clicking buttons — and from **memory carrying facts forward** across turns.

---

## 2. The Building Blocks (what each part does)

| Component | Responsibility |
|---|---|
| **UI** | Chat interface, resume upload/paste, cover letter view, ATS checker |
| **Auth (JWT / Auth0)** | Validates the token before any agent logic runs (mandatory if auth is on) |
| **FastAPI** | Exposes endpoints, validates input/output with Pydantic, hosts the agent |
| **Router Chain** | LLM-driven intent detection → picks which workflow to run |
| **Job Search Chain** | Keyword/job search: fetch jobs → summarize requirements → present |
| **Resume Analysis Chain** | Extract skills → compare to jobs → find gaps → suggest improvements |
| **Cover Letter Chain** | Combine job + resume → generate tailored letter |
| **Prompt Templates** | Reusable, versioned prompts for each chain (consistent LLM output) |
| **Tools** | External API callers (SerpAPI / Google Jobs / Rise or alternative) |
| **LLM (Gemini)** | Reasoning, summarizing, extraction, generation |
| **Memory Store** | Short-term session state: role, city, experience, resume, jobs viewed |
| **Fact Transfer** | Moves relevant facts between chains via memory (e.g. jobs → analysis) |
| **Langfuse** | Traces every run: LLM calls, tool calls, latency, errors, retries |
| **Exception Handling & Fallback** | Catches failures and returns a safe, useful response instead of crashing |

---

## 3. Master Flow Diagram

![Architecture Flow Diagram](diagram_architecture.png)

<details>
<summary>ASCII version</summary>

```
                                   USER
                                     │  (chat message / resume / job pick)
                                     ▼
        ┌──────────────────────────────────────────────────────────┐
        │  UI  — chat · resume upload · cover letter · ATS checker   │
        └──────────────────────────────────────────────────────────┘
                                     │
                                     ▼
                     ┌───────────────────────────────┐
                     │   Auth (Auth0 / JWT validate)  │  ← reject if invalid
                     └───────────────────────────────┘
                                     │
                                     ▼
                     ┌───────────────────────────────┐
                     │  FastAPI  (Pydantic validation)│
                     │        /chat endpoint          │
                     └───────────────────────────────┘
                                     │
                                     ▼
                     ┌───────────────────────────────┐
                     │      RUNNABLE ROUTER CHAIN     │
                     │   (LLM decides user intent)    │
                     └───────────────────────────────┘
                       │            │             │
          ┌────────────┘            │             └────────────┐
          ▼                         ▼                          ▼
 ┌─────────────────┐     ┌─────────────────────┐     ┌────────────────────┐
 │ JOB SEARCH CHAIN│     │ RESUME ANALYSIS CHAIN│     │ COVER LETTER CHAIN │
 │ (RunnableSeq)   │     │   (RunnableSeq)      │     │   (RunnableSeq)    │
 ├─────────────────┤     ├─────────────────────┤     ├────────────────────┤
 │ 1 parse role+   │     │ 1 extract skills     │     │ 1 load job + resume│
 │   city (LLM)    │     │   (LLM)              │     │   from memory      │
 │ 2 fetch jobs    │     │ 2 pull jobs from     │     │ 2 generate letter  │
 │   (External API)│     │   memory             │     │   (LLM)            │
 │ 3 summarize     │     │ 3 compare & find gap │     │ 3 format output    │
 │   (LLM)         │     │   (LLM)              │     │                    │
 │ 4 present list  │     │ 4 suggest fixes(LLM) │     │                    │
 └─────────────────┘     └─────────────────────┘     └────────────────────┘
          │                         │                          │
          ▼                         ▼                          ▼
   External Job API            Gemini LLM                  Gemini LLM
   + Gemini LLM
          │                         │                          │
          └─────────────┬───────────┴──────────────┬───────────┘
                        ▼                           ▼
          ┌───────────────────────────┐  ┌──────────────────────────┐
          │  SHORT-TERM MEMORY STORE  │  │   PROMPT TEMPLATES        │
          │  role · city · experience │  │  (one per chain, reused)  │
          │  resume · jobs_viewed     │  └──────────────────────────┘
          │  (fact transfer between   │
          │   chains via this store)  │
          └───────────────────────────┘
                        │
                        ▼
          ┌───────────────────────────────────────────────┐
          │  LANGFUSE  — traces every run (LLM, tools,      │
          │  latency, errors, retries, full workflow)       │
          └───────────────────────────────────────────────┘
                        │
                        ▼
          ┌───────────────────────────────────────────────┐
          │  EXCEPTION HANDLING + FALLBACK                  │
          │  any failure → safe, friendly response          │
          └───────────────────────────────────────────────┘
                        │
                        ▼
                   RESPONSE → USER
```

</details>

---

## 4. The Three Routes (step by step)

### Route 1 — Job Search (keyword / job search)
```
User: "Python backend developer jobs in Bangalore, 3 yrs exp"
  → Router detects: JOB_SEARCH
  → Job Search Chain (RunnableSequence):
       parse role+city → call External Job API → summarize requirements → format list
  → Save role, city, experience, jobs_viewed to Memory
  → Return 5–10 jobs (title, company, location, summary, link)
```

### Route 2 — Resume Analysis (skill gap)
```
User: "Here is my resume: ..."
  → Router detects: RESUME_ANALYSIS
  → Resume Analysis Chain:
       extract skills → read jobs_viewed from Memory (fact transfer)
       → compare → identify gaps → suggest improvements
  → Save resume + extracted_skills to Memory
  → Return skills owned, gaps, actionable suggestions
```

### Route 3 — Cover Letter
```
User: "Write a cover letter for the TechNova role"
  → Router detects: COVER_LETTER
  → Cover Letter Chain:
       load selected job + resume from Memory → generate tailored letter → format
  → Return personalized, professional cover letter
```

---

## 5. Fact Transfer & Memory (why the agent feels smart)

- **Memory** is short-term and session-scoped. It resets when the session ends.
- It stores: `role`, `city`, `experience`, `resume_text`, `extracted_skills`, `jobs_viewed`, `selected_job`.
- **Fact transfer** = one chain writes a fact, another chain reads it:
  - Job Search writes `jobs_viewed` → Resume Analysis reads it to compare.
  - Resume Analysis writes `resume_text` → Cover Letter reads it to personalize.
- This is why the user never re-enters their role, city, or resume.

---

## 6. Cross-Cutting Concerns (apply to every route)

| Concern | How it works across the whole system |
|---|---|
| **Prompt Templates** | Each chain uses a named, reusable prompt template — consistent, versioned, easy to tune |
| **Short-term Memory Store** | Session store read/written by all chains; resets on session end |
| **Observability (Langfuse)** | Every run = one trace; captures LLM I/O, tool calls, latency, errors, retries |
| **Exception Handling** | Try/except around tool + LLM calls; structured error responses (never raw stack traces) |
| **Fallback** | If a tool/LLM fails, return a helpful message or cached/partial result instead of crashing |
| **Coding Standards** | Modular structure, type hints, Pydantic models, no monolithic files, clean naming |
| **Testing** | Unit tests for tools, chains, memory, routing; integration tests for endpoints |

---

## 7. Request Lifecycle (one message, top to bottom)

```
1. User sends message from UI
2. JWT validated (reject if bad)
3. FastAPI validates payload with Pydantic
4. Langfuse trace starts
5. Memory loaded for this session
6. Router Chain (LLM) decides intent
7. Chosen chain runs its RunnableSequence
      ├─ prompt template fills in
      ├─ tool / LLM calls execute (wrapped in try/except)
      └─ fallback triggers if something fails
8. Memory updated with new facts
9. Langfuse trace closed (with latency + outcome)
10. Pydantic-validated response returned to UI
```

---

## 8. User Flows — Pass & Fail Cases

Every request can succeed (pass) or hit a problem (fail). The system is designed so that **failures never crash** — they return a safe, helpful response and are traced in Langfuse. Below are the key flows.

### Flow A — Job Search

**A1. PASS — jobs found**
```
User: "Python jobs in Bangalore" 
  → Auth OK → Pydantic OK → Router: JOB_SEARCH
  → API returns 8 jobs → summarize → save to memory
  → ✅ Return 8 job cards
```

**A2. FAIL — missing details**
```
User: "find me jobs"
  → Router: JOB_SEARCH but role/city missing in message AND memory
  → ⚠️ No tool call. Agent asks: "What role and city?"
```

**A3. FAIL — external API error / timeout**
```
User: "Python jobs in Bangalore"
  → API call fails (timeout / 500 / rate limit)
  → try/except catches it → retry once → still fails
  → 🔁 Fallback: "Job service is busy right now. Try again shortly,
       or tell me a different role/location."
  → Langfuse logs the error + retry
```

**A4. FAIL — zero results**
```
User: "Quantum blacksmith jobs in Antarctica"
  → API returns empty list
  → ⚠️ Agent: "No matching roles found. Want to broaden the location
       or try a related role?"
```

### Flow B — Resume Analysis

**B1. PASS — resume + jobs in memory**
```
User pastes resume (jobs already searched earlier)
  → Router: RESUME_ANALYSIS
  → extract skills → read jobs_viewed from memory → compare
  → ✅ Return skills owned + gaps + suggestions
```

**B2. FAIL — no prior job search (no jobs to compare)**
```
User pastes resume first, no jobs searched yet
  → jobs_viewed empty in memory
  → ⚠️ Agent extracts skills anyway, then asks:
       "Want me to find matching jobs so I can compare against real roles?"
```

**B3. FAIL — empty / invalid resume text**
```
User: "analyze my resume" but pastes 2 words / gibberish
  → Pydantic + guard check: text too short / not resume-like
  → ⚠️ Agent: "That doesn't look like a full resume. Paste the complete text."
```

**B4. FAIL — LLM extraction error**
```
Resume valid, but Gemini call errors
  → try/except → retry once → fallback
  → 🔁 "I couldn't analyze that right now. Please try again in a moment."
  → Langfuse logs error
```

### Flow C — Cover Letter

**C1. PASS — job + resume both available**
```
User: "cover letter for the TechNova role"
  → Router: COVER_LETTER
  → load selected_job + resume_text from memory → generate
  → ✅ Return tailored cover letter
```

**C2. FAIL — no job selected**
```
User: "write a cover letter" (never picked a job)
  → selected_job missing in memory
  → ⚠️ Agent: "Which job? Here are the ones you viewed: 1..2..3"
```

**C3. FAIL — no resume on file**
```
User: "cover letter for job 2" but no resume shared
  → resume_text missing
  → ⚠️ Agent: "Share your resume first so I can personalize the letter."
```

### Flow D — System-level (applies to all routes)

**D1. FAIL — authentication**
```
Request with missing / expired / invalid JWT
  → Auth layer rejects BEFORE any agent logic
  → ❌ 401 Unauthorized. No LLM/tool calls, no cost incurred.
```

**D2. FAIL — invalid request payload**
```
Malformed body / missing required field
  → Pydantic validation fails
  → ❌ 422 with clear field-level error message
```

**D3. FAIL — unclear intent**
```
User: "hello" / off-topic message
  → Router can't map to a route
  → ⚠️ Agent gives a friendly menu: "I can search jobs, analyze your
       resume, or write a cover letter. What would you like?"
```

### Pass/Fail Decision Diagram

![Pass/Fail Decision Flow](diagram_passfail.png)

<details>
<summary>ASCII version</summary>

```
                        Incoming request
                              │
                    ┌─────────▼─────────┐
                    │  JWT valid?        │──NO──► ❌ 401 Unauthorized
                    └─────────┬─────────┘
                          YES │
                    ┌─────────▼─────────┐
                    │ Payload valid?     │──NO──► ❌ 422 Validation error
                    └─────────┬─────────┘
                          YES │
                    ┌─────────▼─────────┐
                    │ Intent recognized? │──NO──► ⚠️ Ask / show menu
                    └─────────┬─────────┘
                          YES │
                    ┌─────────▼─────────┐
                    │ Required facts in  │──NO──► ⚠️ Ask for missing info
                    │ memory / message?  │
                    └─────────┬─────────┘
                          YES │
                    ┌─────────▼─────────┐
                    │ Tool / LLM call    │──FAIL─► 🔁 Retry once
                    │ succeeds?          │           │
                    └─────────┬─────────┘           └─FAIL─► 🔁 Fallback msg
                          YES │
                              ▼
                        ✅ Success response
                              │
                    (every path traced in Langfuse)
```

</details>

---

## 9. What We Are Building — In One Sentence

A FastAPI + LangChain conversational agent that dynamically routes a user's message to job search, resume analysis, or cover letter generation, uses external APIs and Gemini through reusable prompt templates, carries facts across turns with short-term memory, and is fully observable, tested, standards-compliant, and resilient with exception handling and fallbacks.
