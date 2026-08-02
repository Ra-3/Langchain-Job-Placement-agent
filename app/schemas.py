from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, Field, model_validator


class TraceMetadata(BaseModel):
    id: str
    endpoint: str
    route: str
    status: str = "success"
    latency_ms: int = 0
    started_at: Optional[str] = None


class ChatRequest(BaseModel):
    session_id: Optional[str] = Field(None, description="Session identifier for short-term memory")
    text: Optional[str] = Field(None, description="User message for the agent")
    message: Optional[str] = Field(None, description="Frontend-friendly message alias")

    @model_validator(mode="before")
    @classmethod
    def require_text_or_message(cls, values):
        if isinstance(values, dict) and not values.get("text") and not values.get("message"):
            raise ValueError("Either text or message is required")
        return values


class ChatResponse(BaseModel):
    session_id: Optional[str]
    reply: str
    status: str = "success"
    route: str = "UNKNOWN"
    jobs: List["JobPosting"] = []
    analysis: Optional[Dict[str, Any]] = None
    letter: Optional[str] = None
    letter_meta: Optional[Dict[str, Any]] = Field(
        None,
        description="Cover-letter context for the UI: job_title, company_name, job_link, optimization_tips",
    )
    company: Optional[str] = Field(None, description="Target company for this turn, if any")
    questions: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Clarifying questions (with tappable options) the UI should render",
    )
    memory: Dict[str, Any] = {}
    trace: Optional[TraceMetadata] = None


class JobSearchRequest(BaseModel):
    session_id: Optional[str] = None
    role: str = Field(..., description="Target job role or title")
    location: Optional[str] = Field(None, description="Preferred job location")
    company: Optional[str] = Field(None, description="Target company to focus the search on")
    experience_years: Optional[int] = Field(None, description="Years of experience")
    experience: Optional[Union[str, int]] = Field(None, description="Frontend-friendly experience value")


class JobPosting(BaseModel):
    id: Optional[str] = None
    title: str
    company: Optional[str] = None
    location: Optional[str] = None
    summary: Optional[str] = None
    description: Optional[str] = Field(
        None,
        description="Complete description supplied by the job provider; summary remains card-sized.",
    )
    requirements: List[str] = []
    match: Optional[int] = None
    salary: Optional[str] = None
    link: Optional[str] = None
    url: Optional[str] = None
    source: Optional[str] = Field(
        None, description="Job portal the posting came from (e.g. LinkedIn, Naukri, Adzuna)"
    )


class JobSearchResponse(BaseModel):
    session_id: Optional[str]
    query: str
    query_used: Optional[str] = Field(
        None, description="The LangChain-refined job-board query that was actually sent"
    )
    jobs: List[JobPosting] = []
    status: str = "success"
    route: str = "JOB_SEARCH"
    message: Optional[str] = None
    memory: Dict[str, Any] = {}
    trace: Optional[TraceMetadata] = None


class ResumeAnalysisRequest(BaseModel):
    session_id: Optional[str] = None
    resume_text: str = Field(..., description="Full resume text pasted by the user")
    target_role: Optional[str] = None
    jobs: List[JobPosting] = []
    job: Optional[JobPosting] = Field(
        None,
        description="Single job to target: the analysis benchmarks against THIS posting "
        "and returns a requirement-by-requirement evidence match",
    )
    analysis_type: Optional[str] = Field(
        None,
        description="Analysis mode: ats | keywords | formatting | human (default: full review)",
    )


class DocumentExtractResponse(BaseModel):
    """Session-free text extraction (cover-letter studio resume/JD uploads)."""

    filename: str
    text: str = ""
    characters: int = 0
    status: str = "success"
    route: str = "DOCUMENT_EXTRACT"
    message: Optional[str] = None
    trace: Optional[TraceMetadata] = None


class ResumeUploadResponse(BaseModel):
    session_id: Optional[str]
    filename: str
    resume_text: str = ""
    characters: int = 0
    status: str = "success"
    route: str = "RESUME_UPLOAD"
    message: Optional[str] = None
    memory: Dict[str, Any] = {}
    trace: Optional[TraceMetadata] = None


class ResumeAnalysisResponse(BaseModel):
    session_id: Optional[str]
    extracted_skills: List[str] = []
    skill_gaps: List[str] = []
    improvement_suggestions: List[str] = []
    status: str = "success"
    route: str = "RESUME_ANALYSIS"
    message: Optional[str] = None
    compared_jobs: int = 0
    match: Optional[Dict[str, Any]] = Field(
        None,
        description="Job-targeted evidence match (score, per-requirement rows, gaps) "
        "when a single job was provided",
    )
    job_title: Optional[str] = Field(None, description="Title of the targeted job, when provided")
    company_name: Optional[str] = Field(None, description="Company of the targeted job, when provided")
    memory: Dict[str, Any] = {}
    trace: Optional[TraceMetadata] = None


class CoverLetterRequest(BaseModel):
    session_id: Optional[str] = None
    job_title: Optional[str] = None
    company_name: Optional[str] = None
    job_description: Optional[str] = None
    resume_text: Optional[str] = None
    job: Optional[JobPosting] = None
    tone: Optional[str] = Field("professional", description="Desired tone for the cover letter")
    letter_type: Optional[str] = Field(
        "application",
        description="Letter type: application (posted job) | prospecting (cold outreach) | networking (referral ask)",
    )
    # Studio manual mode: every override is optional, and omitting them keeps
    # the LangChain-managed defaults (auto mode).
    system_prompt: Optional[str] = Field(
        None, description="Manual system prompt; defaults to the LangChain-managed prompt"
    )
    extra_instructions: Optional[str] = Field(
        None, description="Candidate's own emphasis/instructions, appended with top priority"
    )
    temperature: Optional[float] = Field(
        None, ge=0.0, le=1.0, description="Manual sampling temperature; defaults to the task's value"
    )
    use_company_intel: bool = Field(
        True, description="Tailor with live company research when a company is named"
    )


class CompanySuggestRequest(BaseModel):
    query: str = Field(..., description="Company name as the user typed it")
    role: Optional[str] = Field(None, description="Target role, for disambiguation")


class CompanySuggestResponse(BaseModel):
    input: str
    name: str
    reason: str = ""
    confidence: str = "low"
    alternatives: List[str] = []
    grounded: bool = False
    status: str = "success"


class CompanyIntelRequest(BaseModel):
    session_id: Optional[str] = None
    company: str = Field(..., description="Company to research")
    role: Optional[str] = None


class CompanyIntelResponse(BaseModel):
    company: str
    intel: Optional[Dict[str, Any]] = None
    status: str = "success"
    message: Optional[str] = None


class CoverLetterRefineRequest(BaseModel):
    session_id: Optional[str] = None
    instruction: str = Field(..., description="What to change in the letter, in plain language")
    cover_letter: Optional[str] = Field(
        None, description="Current draft; defaults to the session's last generated letter"
    )


class CoverLetterResponse(BaseModel):
    session_id: Optional[str]
    cover_letter: str
    status: str = "success"
    route: str = "COVER_LETTER"
    message: Optional[str] = None
    job_title: Optional[str] = Field(None, description="Role the letter targets")
    company_name: Optional[str] = Field(None, description="Company the letter targets")
    job_link: Optional[str] = Field(
        None, description="Job-board posting URL for the targeted job, when known"
    )
    optimization_tips: List[str] = Field(
        default_factory=list,
        description="Evidence-grounded ways to strengthen this letter for this posting",
    )
    memory: Dict[str, Any] = {}
    trace: Optional[TraceMetadata] = None


class MemoryResponse(BaseModel):
    session_id: str
    memory: Dict[str, Any] = {}


class HealthResponse(BaseModel):
    status: str = "ok"
    service: str = "job-agent"


try:
    ChatResponse.model_rebuild()
except Exception:
    pass
