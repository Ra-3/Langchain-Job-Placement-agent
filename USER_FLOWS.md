# User Flows — Pass & Fail Cases (with Examples)

Sequence diagrams showing how a real user request travels through the system, for both **successful (PASS)** and **failure (FAIL)** cases. Each diagram uses a concrete example conversation.

> Diagrams use [Mermaid](https://mermaid.js.org/). They render automatically on GitHub, GitLab, VS Code (with a Mermaid extension), and most modern markdown viewers.

## Participants (actors in every diagram)

| Actor | Role |
|---|---|
| **User** | The job seeker chatting with the agent |
| **UI** | Chat / resume upload / cover letter frontend |
| **Auth** | Auth0 / JWT validation layer |
| **API** | FastAPI `/chat` endpoint + Pydantic validation |
| **Router** | LLM-driven intent router chain |
| **Chain** | The selected workflow (Job Search / Resume / Cover Letter) |
| **Memory** | Short-term session store |
| **Tool** | External job API (SerpAPI / Google Jobs / Rise) |
| **LLM** | Gemini model |
| **Langfuse** | Observability / tracing |

---

## 1. Job Search

### 1.1 PASS — jobs found

**Example:** *"Find Python backend developer jobs in Bangalore, I have 3 years experience."*

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant Auth
    participant API
    participant Router
    participant Chain as JobSearch Chain
    participant Memory
    participant Tool as Job API
    participant LLM as Gemini
    participant LF as Langfuse

    User->>UI: "Python backend jobs in Bangalore, 3 yrs exp"
    UI->>Auth: request + JWT
    Auth-->>API: token valid ✅
    API->>API: Pydantic validation ✅
    API->>LF: start trace
    API->>Router: user message
    Router->>LLM: classify intent
    LLM-->>Router: JOB_SEARCH (role, city, exp)
    Router->>Chain: route = JOB_SEARCH
    Chain->>Tool: search(role="Python backend", city="Bangalore")
    Tool-->>Chain: 8 job listings
    Chain->>LLM: summarize requirements
    LLM-->>Chain: clean summaries
    Chain->>Memory: save role, city, exp, jobs_viewed
    Chain-->>API: 8 formatted job cards
    API->>LF: close trace (success, latency)
    API-->>UI: 200 OK + jobs
    UI-->>User: "Here are 8 Python roles in Bangalore..."
```

### 1.2 FAIL — missing details (needs more info)

**Example:** *"Find me some jobs."* (no role, no city, memory empty)

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant API
    participant Router
    participant Memory
    participant LLM as Gemini

    User->>UI: "find me some jobs"
    UI->>API: request + JWT (valid)
    API->>Router: user message
    Router->>LLM: classify intent
    LLM-->>Router: JOB_SEARCH but role/city missing
    Router->>Memory: read role, city
    Memory-->>Router: empty ⚠️
    Note over Router: No tool call made (nothing to search)
    Router-->>API: need more info
    API-->>UI: 200 OK (clarifying question)
    UI-->>User: "Sure! What role and which city?"
```

### 1.3 FAIL — external API error → retry → fallback

**Example:** *"Python jobs in Bangalore"* but the job API times out.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant API
    participant Chain as JobSearch Chain
    participant Tool as Job API
    participant LF as Langfuse

    User->>UI: "Python jobs in Bangalore"
    UI->>API: request + JWT (valid)
    API->>Chain: route = JOB_SEARCH
    Chain->>Tool: search(...)
    Tool--xChain: timeout / 500 ❌
    Note over Chain: try/except caught
    Chain->>Tool: retry once
    Tool--xChain: still failing ❌
    Chain->>LF: log error + retry
    Note over Chain: 🔁 fallback triggered
    Chain-->>API: safe fallback message
    API-->>UI: 200 OK (friendly error)
    UI-->>User: "Job service is busy right now. Try again shortly, or give me a different role/location."
```

### 1.4 FAIL — zero results

**Example:** *"Quantum blacksmith jobs in Antarctica."*

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant Chain as JobSearch Chain
    participant Tool as Job API

    User->>UI: "Quantum blacksmith jobs in Antarctica"
    UI->>Chain: route = JOB_SEARCH
    Chain->>Tool: search(...)
    Tool-->>Chain: [] empty list
    Note over Chain: results = 0 ⚠️
    Chain-->>UI: no-match message
    UI-->>User: "No matching roles found. Want to broaden the location or try a related role?"
```

---

## 2. Resume Analysis (Skill Gap)

### 2.1 PASS — resume + prior jobs in memory

**Example:** User pastes their resume after already searching for jobs.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant API
    participant Router
    participant Chain as Resume Chain
    participant Memory
    participant LLM as Gemini
    participant LF as Langfuse

    User->>UI: pastes resume text
    UI->>API: request + JWT (valid)
    API->>LF: start trace
    API->>Router: user message
    Router->>LLM: classify intent
    LLM-->>Router: RESUME_ANALYSIS
    Router->>Chain: route = RESUME_ANALYSIS
    Chain->>LLM: extract skills from resume
    LLM-->>Chain: [Python, Flask, MySQL, Git]
    Chain->>Memory: read jobs_viewed (fact transfer)
    Memory-->>Chain: 8 jobs from earlier search
    Chain->>LLM: compare skills vs job requirements
    LLM-->>Chain: gaps + suggestions
    Chain->>Memory: save resume_text, extracted_skills
    Chain-->>API: skills owned + gaps + suggestions
    API->>LF: close trace (success)
    API-->>UI: 200 OK
    UI-->>User: "You have Python, Flask... Gaps: FastAPI, AWS, Docker. Suggestions: ..."
```

### 2.2 FAIL — no prior job search (nothing to compare)

**Example:** User pastes resume as the very first message.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant Chain as Resume Chain
    participant Memory
    participant LLM as Gemini

    User->>UI: pastes resume (first message)
    UI->>Chain: route = RESUME_ANALYSIS
    Chain->>LLM: extract skills
    LLM-->>Chain: [Python, Flask, MySQL, Git]
    Chain->>Memory: read jobs_viewed
    Memory-->>Chain: empty ⚠️
    Note over Chain: skills extracted, but no jobs to compare against
    Chain-->>UI: skills + offer to search jobs
    UI-->>User: "Got your skills. Want me to find matching jobs so I can compare against real roles?"
```

### 2.3 FAIL — invalid / empty resume text

**Example:** *"analyze my resume"* but pastes only two words.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant API
    participant Chain as Resume Chain

    User->>UI: "analyze my resume: hi there"
    UI->>API: request + JWT (valid)
    API->>Chain: route = RESUME_ANALYSIS
    Chain->>Chain: guard check (length / resume-like?)
    Note over Chain: text too short / not a resume ⚠️
    Chain-->>API: validation message
    API-->>UI: 200 OK (guidance)
    UI-->>User: "That doesn't look like a full resume. Please paste the complete text."
```

### 2.4 FAIL — LLM extraction error → retry → fallback

**Example:** Valid resume, but the Gemini call errors.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant Chain as Resume Chain
    participant LLM as Gemini
    participant LF as Langfuse

    User->>UI: pastes valid resume
    UI->>Chain: route = RESUME_ANALYSIS
    Chain->>LLM: extract skills
    LLM--xChain: error ❌
    Chain->>LLM: retry once
    LLM--xChain: still failing ❌
    Chain->>LF: log error + retry
    Note over Chain: 🔁 fallback
    Chain-->>UI: safe message
    UI-->>User: "I couldn't analyze that right now. Please try again in a moment."
```

---

## 3. Cover Letter

### 3.1 PASS — job + resume both available

**Example:** *"Write a cover letter for the TechNova role."*

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant API
    participant Router
    participant Chain as CoverLetter Chain
    participant Memory
    participant LLM as Gemini
    participant LF as Langfuse

    User->>UI: "cover letter for the TechNova role"
    UI->>API: request + JWT (valid)
    API->>LF: start trace
    API->>Router: user message
    Router->>LLM: classify intent
    LLM-->>Router: COVER_LETTER (job = TechNova)
    Router->>Chain: route = COVER_LETTER
    Chain->>Memory: read selected_job + resume_text
    Memory-->>Chain: TechNova job + resume ✅
    Chain->>LLM: generate tailored letter
    LLM-->>Chain: personalized cover letter
    Chain-->>API: formatted letter
    API->>LF: close trace (success)
    API-->>UI: 200 OK
    UI-->>User: "Here's your cover letter for TechNova: Dear Hiring Manager..."
```

### 3.2 FAIL — no job selected

**Example:** *"Write a cover letter"* but the user never picked a job.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant Chain as CoverLetter Chain
    participant Memory

    User->>UI: "write a cover letter"
    UI->>Chain: route = COVER_LETTER
    Chain->>Memory: read selected_job
    Memory-->>Chain: none ⚠️
    Chain->>Memory: read jobs_viewed (for options)
    Memory-->>Chain: 8 jobs
    Chain-->>UI: ask which job
    UI-->>User: "Which job? Here are the ones you viewed: 1) Acme  2) TechNova  3) ..."
```

### 3.3 FAIL — no resume on file

**Example:** *"Cover letter for job 2"* but no resume was ever shared.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant Chain as CoverLetter Chain
    participant Memory

    User->>UI: "cover letter for job 2"
    UI->>Chain: route = COVER_LETTER
    Chain->>Memory: read resume_text
    Memory-->>Chain: none ⚠️
    Note over Chain: cannot personalize without resume
    Chain-->>UI: request resume
    UI-->>User: "Share your resume first so I can personalize the letter."
```

---

## 4. System-Level Failures (apply to any route)

### 4.1 FAIL — authentication (blocked before any processing)

**Example:** Request with an expired or missing JWT.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant Auth
    participant API

    User->>UI: any message
    UI->>Auth: request + JWT (expired/invalid)
    Auth--xUI: ❌ 401 Unauthorized
    Note over Auth,API: rejected before agent logic — no LLM/tool calls, no cost
    UI-->>User: "Your session expired. Please log in again."
```

### 4.2 FAIL — invalid request payload

**Example:** Malformed body / missing required field.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant API

    User->>UI: sends message
    UI->>API: malformed body
    API->>API: Pydantic validation
    API--xUI: ❌ 422 Unprocessable Entity
    Note over API: clear field-level error, no processing
    UI-->>User: "Something went wrong sending that. Please retry."
```

### 4.3 FAIL — unclear intent

**Example:** *"hello"* / off-topic message.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI
    participant Router
    participant LLM as Gemini

    User->>UI: "hello"
    UI->>Router: user message
    Router->>LLM: classify intent
    LLM-->>Router: no clear route ⚠️
    Router-->>UI: menu / capabilities
    UI-->>User: "I can search jobs, analyze your resume, or write a cover letter. What would you like?"
```

---

## 5. End-to-End Happy Path (all three routes in one session)

Shows how **memory carries facts forward** so the user never repeats themselves.

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Agent
    participant Memory

    Note over User,Memory: Turn 1 — Job Search
    User->>Agent: "Python backend jobs in Bangalore, 3 yrs"
    Agent->>Memory: save role, city, exp, jobs_viewed
    Agent-->>User: 8 job listings

    Note over User,Memory: Turn 2 — Resume Analysis
    User->>Agent: pastes resume
    Agent->>Memory: read jobs_viewed (reuse!)
    Agent->>Memory: save resume_text, skills
    Agent-->>User: skill gaps + suggestions

    Note over User,Memory: Turn 3 — Cover Letter
    User->>Agent: "cover letter for TechNova"
    Agent->>Memory: read job + resume (reuse!)
    Agent-->>User: tailored cover letter

    Note over User,Memory: Session ends → memory resets
```

---

## Legend

| Symbol | Meaning |
|---|---|
| `->>` solid arrow | request / call |
| `-->>` dashed arrow | response / return |
| `--x` cross arrow | failure / rejection |
| ✅ | success gate passed |
| ⚠️ | needs more info / soft stop |
| ❌ | blocked / hard failure |
| 🔁 | retry then fallback |
| `Note over` | internal decision or state |
