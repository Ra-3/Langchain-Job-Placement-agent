"""LangChain-native LLM layer.

Every LLM touchpoint is built from LangChain primitives:

- ``ChatPromptTemplate`` + ``MessagesPlaceholder`` render prompts and splice
  in the session's recent chat history (templates live in ``app/prompts.py``).
- ``PydanticOutputParser`` gives the intent router and resume analyzer typed,
  validated outputs (``ChatIntent``, ``ResumeInsights``) with generated format
  instructions instead of hand-written JSON shapes.
- ``with_fallbacks`` implements the Gemini -> Groq provider failover.
- ``RunnableLambda`` annotates the active Langfuse span with the model that
  actually answered after a failover.
- Chains run through ``ainvoke`` so FastAPI's event loop never blocks on a
  provider timeout.

Public functions return ``None`` on any failure so agent workflows keep their
deterministic fallbacks.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any, Callable, Dict, Iterator, List, Literal, Optional, Sequence, Tuple

from langchain_core.chat_history import InMemoryChatMessageHistory
from langchain_core.messages import AIMessage, BaseMessage, trim_messages
from langchain_core.output_parsers import PydanticOutputParser, StrOutputParser
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.runnables import RunnableLambda, RunnablePassthrough
from langchain_core.runnables.history import RunnableWithMessageHistory
from pydantic import BaseModel, Field

from app import prompts
from app.core.config import settings
from app.core.observability import annotate_current_span, trace_workflow


logger = logging.getLogger(__name__)


class ChatIntent(BaseModel):
    """Routing decision for one chat message; must match the routes in
    agent_service.handle_chat."""

    intent: Literal[
        "job_search", "resume_analysis", "cover_letter", "career_advice", "greeting"
    ] = "greeting"
    role: Optional[str] = Field(None, description="Job title exactly as the user said it")
    location: Optional[str] = Field(None, description="City or region, if mentioned")
    company: Optional[str] = Field(
        None, description="Employer name when the user targets a specific company"
    )
    follow_up: bool = Field(
        False,
        description="True only when the user is refining or continuing a previous JOB SEARCH",
    )
    needs_more_context: bool = Field(False, description="True when the request is too vague to act on")


class ResumeInsights(BaseModel):
    """Structured output for the resume analysis chain; the three lists feed
    the Skill Gap panel."""

    extracted_skills: List[str] = Field(default_factory=list)
    skill_gaps: List[str] = Field(default_factory=list)
    improvement_suggestions: List[str] = Field(default_factory=list)


class SearchPlan(BaseModel):
    """Structured output for the search-planning chain: a refined Google Jobs
    query built from the candidate profile and any company intel."""

    query: str = Field("", description="Single lowercase job-board query line")
    alternate_query: Optional[str] = Field(
        None, description="Broader fallback query for when the first returns nothing"
    )
    focus_keywords: List[str] = Field(
        default_factory=list,
        description="Skills/keywords to prioritize when ranking results",
    )


class ClarifyingQuestion(BaseModel):
    """One question the chat UI asks the user, with tappable answer options."""

    question: str
    options: List[str] = Field(default_factory=list)


class CompanyIntel(BaseModel):
    """Structured output for the company-intel chain, grounded in live
    internet findings about the target company."""

    summary: str = ""
    what_they_do: str = Field(
        "", description="What the company builds/sells, its business model and customers"
    )
    role_rationale: str = Field(
        "", description="Why this role likely exists right now (growth, new product, backfill)"
    )
    values_culture: List[str] = Field(default_factory=list)
    recent_news: List[str] = Field(default_factory=list)
    tech_stack: List[str] = Field(default_factory=list)
    hiring_insights: List[str] = Field(default_factory=list)
    search_keywords: List[str] = Field(default_factory=list)
    tailoring_tips: List[str] = Field(default_factory=list)
    clarifying_questions: List[ClarifyingQuestion] = Field(default_factory=list)


class CompanySuggestion(BaseModel):
    """Structured output for the company-name suggestion chain: the canonical
    employer name that best matches what the user typed."""

    name: str = Field("", description="Best-suited official company name")
    reason: str = Field("", description="One short line on why this is the best match")
    confidence: Literal["high", "medium", "low"] = "low"
    alternatives: List[str] = Field(
        default_factory=list, description="Other plausible companies the user may have meant"
    )


class InterviewPrep(BaseModel):
    """Structured output for the interview-preparation chain."""

    technical_questions: List[str] = Field(default_factory=list)
    behavioral_questions: List[str] = Field(default_factory=list)
    questions_to_ask: List[str] = Field(default_factory=list)
    star_stories: List[str] = Field(
        default_factory=list,
        description="STAR stories grounded ONLY in the candidate's real resume/achievements",
    )


_INTENT_PARSER = PydanticOutputParser(pydantic_object=ChatIntent)
_RESUME_PARSER = PydanticOutputParser(pydantic_object=ResumeInsights)
_INTERVIEW_PARSER = PydanticOutputParser(pydantic_object=InterviewPrep)
_SEARCH_PLAN_PARSER = PydanticOutputParser(pydantic_object=SearchPlan)
_COMPANY_INTEL_PARSER = PydanticOutputParser(pydantic_object=CompanyIntel)
_COMPANY_SUGGEST_PARSER = PydanticOutputParser(pydantic_object=CompanySuggestion)


# Single control point for sampling behaviour. Every chain looks up its
# temperature here, so tuning creativity vs. precision is done only in this
# LangChain layer - never from services or the API surface. Precise/structured
# tasks stay at 0; drafting tasks get controlled headroom.
TASK_TEMPERATURES: Dict[str, float] = {
    "intent": 0.0,
    "resume_insights": 0.0,
    "interview_prep": 0.0,
    "company_suggest": 0.0,
    "search_plan": 0.1,
    "company_intel": 0.2,
    "tailor_resume": 0.3,
    "company_research": 0.4,
    "career_advice": 0.6,
    "followup_email": 0.6,
    "cover_letter": 0.7,
    # Refinement edits an existing draft, so it gets less creative headroom
    # than first-draft writing.
    "cover_letter_refine": 0.4,
}


def _task_temperature(task: str) -> float:
    return TASK_TEMPERATURES.get(task, 0.0)


def _langfuse_config() -> Dict[str, Any]:
    """Attach the Langfuse LangChain callback so every chain run is captured as
    a generation with model name and token usage."""

    if not settings.langfuse_enabled:
        return {}
    try:
        from langfuse.langchain import CallbackHandler
    except ImportError:
        return {}
    return {"callbacks": [CallbackHandler()]}


def _chat_models(temperature: float = 0.0) -> Iterator[Tuple[str, Any]]:
    """Yield configured LangChain chat models in failover order. Temperature is
    fixed at construction: wrapping it in a ConfigurableField turned out to
    buffer astream into a single chunk (DynamicRunnable does not stream when a
    'configurable' config is applied in this LangChain version)."""

    from langchain_openai import ChatOpenAI

    def _build(api_key: str, base_url: str, model: str, extra: Optional[Dict[str, Any]] = None) -> Any:
        return ChatOpenAI(
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature,
            timeout=15,
            max_retries=1,
            **(extra or {}),
        )

    if settings.gemini_api_key:
        yield ("gemini", _build(settings.gemini_api_key, settings.gemini_base_url, settings.gemini_model_name))

    if settings.groq_api_key:
        groq_extra: Optional[Dict[str, Any]] = None
        if "qwen" in (settings.groq_model_name or "").lower():
            # Qwen on Groq is a hybrid reasoning model: let it think internally
            # but return only the final answer, so structured JSON parsing and
            # streamed replies stay clean. Groq-specific params must ride in
            # extra_body - the OpenAI SDK rejects them as top-level kwargs.
            groq_extra = {"extra_body": {"reasoning_format": "hidden"}}
        yield ("groq", _build(settings.groq_api_key, settings.groq_base_url, settings.groq_model_name, groq_extra))


def _failover_llm(temperature: float = 0.0) -> Optional[Any]:
    """Single runnable that tries providers in order via with_fallbacks."""

    models = [model for _, model in _chat_models(temperature)]
    if not models:
        return None
    primary, *backups = models
    return primary.with_fallbacks(backups) if backups else primary


def _note_provider(message: AIMessage) -> AIMessage:
    """Record which model actually answered (visible after a failover)."""

    model_name = (message.response_metadata or {}).get("model_name")
    if model_name:
        annotate_current_span(metadata={"model": model_name})
    return message


_THINK_BLOCK = re.compile(r"<think>.*?</think>\s*", flags=re.DOTALL)


def _strip_reasoning(message: AIMessage) -> AIMessage:
    """Drop <think>...</think> traces some reasoning models (Qwen) emit, so
    downstream parsers and users only ever see the final answer. No-op for
    models that don't think out loud."""

    if isinstance(message.content, str) and "<think>" in message.content:
        message.content = _THINK_BLOCK.sub("", message.content).strip()
    return message


@trace_workflow("llm-completion")
async def _complete(
    system: str,
    user: str,
    task: str = "default",
    history: Sequence[BaseMessage] = (),
    temperature: Optional[float] = None,
) -> Optional[str]:
    """Free-text completion: prompt | llm(+fallbacks) | parser. The system and
    user strings are passed as data, never re-parsed as templates. Sampling
    temperature comes from the task's entry in TASK_TEMPERATURES unless the
    user explicitly overrode it (cover-letter studio manual mode)."""

    llm = _failover_llm(temperature if temperature is not None else _task_temperature(task))
    if llm is None:
        return None

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", "{system}"),
            MessagesPlaceholder("history", optional=True),
            ("human", "{user}"),
        ]
    )
    chain = prompt | llm | RunnableLambda(_note_provider) | RunnableLambda(_strip_reasoning) | StrOutputParser()
    try:
        content = await chain.ainvoke(
            {"system": system, "user": user, "history": list(history)},
            config=_langfuse_config(),
        )
    except Exception:
        logger.warning("Every LLM provider failed for this completion.", exc_info=True)
        annotate_current_span(level="ERROR", status_message="all providers failed")
        return None
    return content or None


@trace_workflow("llm-structured")
async def _structured(
    system: str,
    user_template: str,
    variables: Dict[str, Any],
    parser: PydanticOutputParser,
    task: str = "default",
    history: Sequence[BaseMessage] = (),
) -> Optional[BaseModel]:
    """Schema-validated completion. The parser both writes the format
    instructions into the prompt and validates the model's reply. Sampling
    temperature comes from the task's entry in TASK_TEMPERATURES."""

    llm = _failover_llm(_task_temperature(task))
    if llm is None:
        return None

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", system),
            MessagesPlaceholder("history", optional=True),
            ("human", user_template),
        ]
    ).partial(format_instructions=parser.get_format_instructions())
    chain = prompt | llm | RunnableLambda(_note_provider) | RunnableLambda(_strip_reasoning) | parser
    try:
        return await chain.ainvoke(
            {**variables, "history": list(history)},
            config=_langfuse_config(),
        )
    except Exception:
        logger.warning("Structured LLM chain failed; using deterministic fallback.", exc_info=True)
        annotate_current_span(level="ERROR", status_message="structured chain failed")
        return None


async def infer_chat_intent_with_langchain(
    message: str,
    context: Optional[dict[str, Any]] = None,
    history: Sequence[BaseMessage] = (),
) -> Optional[Dict[str, Any]]:
    result = await _structured(
        prompts.INTENT_SYSTEM,
        prompts.INTENT_USER,
        {
            "message": message,
            "context": json.dumps(context or {}, ensure_ascii=False),
        },
        _INTENT_PARSER,
        task="intent",
        history=history,
    )
    return result.model_dump() if isinstance(result, ChatIntent) else None


async def plan_job_search_with_langchain(
    role: str,
    location: Optional[str] = None,
    experience: Optional[str] = None,
    skills: Optional[List[str]] = None,
    company: Optional[str] = None,
    company_keywords: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Turn the candidate profile (and any company intel) into a refined
    job-board query plus a broader fallback query and ranking keywords."""

    result = await _structured(
        prompts.SEARCH_PLAN_SYSTEM,
        prompts.SEARCH_PLAN_USER,
        {
            "role": role,
            "location": location or "unspecified",
            "experience": experience or "unspecified",
            "skills": ", ".join(skills or []) or "unknown",
            "company": company or "none",
            "company_keywords": ", ".join(company_keywords or []) or "none",
        },
        _SEARCH_PLAN_PARSER,
        task="search_plan",
    )
    return result.model_dump() if isinstance(result, SearchPlan) else None


async def research_company_intel_with_langchain(
    company: str,
    role: Optional[str] = None,
    findings: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Distill live internet findings about a company into a brief, search
    keywords, tailoring tips, and clarifying questions for the chat UI."""

    findings_block = "\n".join(f"- {finding}" for finding in (findings or []))
    result = await _structured(
        prompts.COMPANY_INTEL_SYSTEM,
        prompts.COMPANY_INTEL_USER,
        {
            "company": company,
            "role": role or "unspecified",
            "findings": findings_block or "(no findings available)",
        },
        _COMPANY_INTEL_PARSER,
        task="company_intel",
    )
    return result.model_dump() if isinstance(result, CompanyIntel) else None


async def generate_resume_insights_with_langchain(
    resume_text: str,
    target_role: Optional[str] = None,
    analysis_type: Optional[str] = None,
    job_context: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    result = await _structured(
        prompts.RESUME_INSIGHTS_SYSTEM,
        prompts.RESUME_INSIGHTS_USER,
        {
            "analysis_focus": prompts.RESUME_ANALYSIS_FOCUS.get(
                analysis_type or "", prompts.RESUME_ANALYSIS_FOCUS_DEFAULT
            ),
            "target_role": target_role or "unspecified",
            "job_context": job_context
            or "(no specific posting - benchmark against typical postings for the role)",
            "resume_text": resume_text,
        },
        _RESUME_PARSER,
        task="resume_insights",
    )
    return result.model_dump() if isinstance(result, ResumeInsights) else None


def _window_history(inputs: Dict[str, Any]) -> list[BaseMessage]:
    """Trim the injected history to a rolling window before it hits the prompt."""
    messages = inputs.get("history") or []
    if not messages:
        return []
    return trim_messages(
        messages,
        max_tokens=8,
        token_counter=len,
        strategy="last",
        start_on="human",
    )


def _career_chain() -> Optional[Any]:
    """Inner career-advice chain. No _note_provider step: a plain
    RunnableLambda buffers the whole message and would collapse astream into a
    single chunk; the Langfuse callback still records the responding model."""

    llm = _failover_llm(_task_temperature("career_advice"))
    if llm is None:
        return None
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", prompts.CAREER_ADVICE_SYSTEM),
            MessagesPlaceholder("history"),
            ("human", prompts.CAREER_ADVICE_USER),
        ]
    )
    return (
        RunnablePassthrough.assign(history=RunnableLambda(_window_history))
        | prompt
        | llm
        | StrOutputParser()
    )


def _career_advice_runnable(
    get_history: Optional[Callable[[str], Any]] = None,
) -> Optional[Any]:
    """Career-advice chain wrapped in RunnableWithMessageHistory: the wrapper
    injects the session history into MessagesPlaceholder('history') and records
    the question/answer pair after the chain completes. Used for the
    non-streaming path only - the wrapper buffers astream output."""

    chain = _career_chain()
    if chain is None:
        return None

    def _throwaway_history(_session_id: str) -> InMemoryChatMessageHistory:
        # No session attached: use a fresh history so the chain still runs.
        return InMemoryChatMessageHistory()

    return RunnableWithMessageHistory(
        chain,
        get_session_history=get_history or _throwaway_history,
        input_messages_key="message",
        history_messages_key="history",
    )


def _career_config() -> Dict[str, Any]:
    config = _langfuse_config()
    config.setdefault("configurable", {})
    # RunnableWithMessageHistory requires a session_id; the get_history
    # closure already targets the right session, so the value is nominal.
    config["configurable"]["session_id"] = "session"
    return config


async def generate_career_advice_with_langchain(
    message: str,
    context: Optional[dict[str, Any]] = None,
    get_history: Optional[Callable[[str], Any]] = None,
) -> Optional[str]:
    runnable = _career_advice_runnable(get_history)
    if runnable is None:
        return None
    try:
        result = await runnable.ainvoke(
            {"message": message, "context": json.dumps(context or {}, ensure_ascii=False)},
            config=_career_config(),
        )
    except Exception:
        logger.warning("Career advice chain failed; using deterministic fallback.", exc_info=True)
        annotate_current_span(level="ERROR", status_message="career advice chain failed")
        return None
    return result or None


async def stream_career_advice_with_langchain(
    message: str,
    context: Optional[dict[str, Any]] = None,
    history: Sequence[BaseMessage] = (),
) -> AsyncIterator[str]:
    """Token stream via astream over the inner chain (the history wrapper
    buffers streams, so the caller passes history and records the turn).
    Exceptions propagate so the caller can decide on a fallback."""

    chain = _career_chain()
    if chain is None:
        return
    async for chunk in chain.astream(
        {
            "message": message,
            "context": json.dumps(context or {}, ensure_ascii=False),
            "history": list(history),
        },
        config=_langfuse_config(),
    ):
        if chunk:
            yield chunk


def cover_letter_controls() -> Dict[str, Any]:
    """The auto-selected generation controls, exposed so the cover-letter
    studio popup can show (and let the user override) the real defaults."""
    return {
        "system_prompt": prompts.COVER_LETTER_SYSTEM,
        "user_template": prompts.COVER_LETTER_USER,
        "temperature": _task_temperature("cover_letter"),
        "letter_types": prompts.COVER_LETTER_STYLES,
        "tones": ["professional", "friendly", "confident", "enthusiastic", "formal"],
    }


async def generate_cover_letter_with_langchain(
    job_title: str,
    company_name: str,
    job_description: str,
    resume_text: str,
    tone: Optional[str] = "professional",
    letter_type: Optional[str] = "application",
    system_prompt: Optional[str] = None,
    extra_instructions: Optional[str] = None,
    temperature: Optional[float] = None,
    company_intel: Optional[Dict[str, Any]] = None,
    proof_points: Optional[str] = None,
) -> Optional[str]:
    """First-draft cover letter. The studio can override the system prompt and
    temperature (manual mode) and add per-company context: live company intel
    and the user's own emphasis instructions, which always take priority.
    `proof_points` is the pre-computed evidence check (verified strengths +
    unproven requirements) that grounds every claim in the real resume."""

    user_prompt = prompts.COVER_LETTER_USER.format(
        tone=tone or "professional",
        letter_style=prompts.COVER_LETTER_STYLES.get(
            letter_type or "application", prompts.COVER_LETTER_STYLES["application"]
        ),
        job_title=job_title,
        company_name=company_name,
        job_description=job_description,
        resume_text=resume_text,
    )
    if company_intel:
        intel_lines = []
        if company_intel.get("summary"):
            intel_lines.append(company_intel["summary"])
        if company_intel.get("what_they_do"):
            intel_lines.append(company_intel["what_they_do"])
        if company_intel.get("role_rationale"):
            intel_lines.append("Why this role likely exists: " + company_intel["role_rationale"])
        if company_intel.get("values_culture"):
            intel_lines.append("Values/culture: " + ", ".join(company_intel["values_culture"][:5]))
        if company_intel.get("recent_news"):
            intel_lines.append("Recent developments: " + "; ".join(company_intel["recent_news"][:3]))
        if company_intel.get("tech_stack"):
            intel_lines.append("Known tech stack: " + ", ".join(company_intel["tech_stack"][:8]))
        if company_intel.get("tailoring_tips"):
            intel_lines.extend(f"- {tip}" for tip in company_intel["tailoring_tips"][:4])
        if intel_lines:
            user_prompt += (
                f"\n\nWhat live research says about {company_name} "
                "(use it to tailor the letter, never quote it verbatim):\n"
                + "\n".join(intel_lines)
            )
    if proof_points:
        user_prompt += (
            "\n\nEvidence check of the resume against this job's requirements "
            "(ground every claim in these facts):\n" + proof_points
        )
    if extra_instructions and extra_instructions.strip():
        user_prompt += (
            "\n\nInstructions from the candidate (these take priority over everything above):\n"
            + extra_instructions.strip()
        )

    return await _complete(
        (system_prompt or "").strip() or prompts.COVER_LETTER_SYSTEM,
        user_prompt,
        task="cover_letter",
        temperature=temperature,
    )


async def suggest_company_name_with_langchain(
    query: str,
    role: Optional[str] = None,
    findings: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Resolve what the user typed into the best-suited official company name.
    The suggestion can be wrong, so callers must present it for human
    confirmation rather than silently replacing the user's input."""

    findings_block = "\n".join(f"- {finding}" for finding in (findings or []))
    result = await _structured(
        prompts.COMPANY_SUGGEST_SYSTEM,
        prompts.COMPANY_SUGGEST_USER,
        {
            "query": query,
            "role": role or "unspecified",
            "findings": findings_block or "(no findings available)",
        },
        _COMPANY_SUGGEST_PARSER,
        task="company_suggest",
    )
    return result.model_dump() if isinstance(result, CompanySuggestion) else None


async def refine_cover_letter_with_langchain(
    cover_letter: str,
    instruction: str,
    job_title: str,
    company_name: str,
    job_description: str,
    resume_text: str,
) -> Optional[str]:
    """Apply one conversational instruction to the current cover letter draft
    and return the full updated letter."""
    return await _complete(
        prompts.COVER_LETTER_REFINE_SYSTEM,
        prompts.COVER_LETTER_REFINE_USER.format(
            instruction=instruction,
            job_title=job_title or "the role",
            company_name=company_name or "the company",
            job_description=job_description or "not provided",
            resume_text=resume_text or "not provided",
            cover_letter=cover_letter,
        ),
        task="cover_letter_refine",
    )


async def tailor_resume_with_langchain(
    job_title: str,
    company_name: str,
    job_description: str,
    resume_text: str,
    style: Optional[str] = None,
    proof_points: Optional[str] = None,
    approved_evidence: Optional[str] = None,
) -> Optional[str]:
    """Reword/reorder the master resume for one job. The system prompt forbids
    inventing experience; the caller shows a diff and requires user approval.
    `style` picks who the rewrite must appeal to (ats | human | networking);
    `proof_points` grounds the rewrite in the pre-computed evidence check;
    `approved_evidence` contains source-labelled facts the user explicitly
    selected and is the only material that may add claims absent from the base."""
    user_prompt = prompts.TAILOR_RESUME_USER.format(
        job_title=job_title,
        company_name=company_name,
        job_description=job_description,
        tailoring_focus=prompts.TAILOR_RESUME_STYLES.get(
            style or "", prompts.TAILOR_RESUME_STYLE_DEFAULT
        ),
        resume_text=resume_text,
    )
    if proof_points:
        user_prompt += (
            "\n\nEvidence check of this resume against the job's requirements "
            "(emphasize the verified strengths; never fabricate the unproven ones):\n"
            + proof_points
        )
    if approved_evidence:
        user_prompt += (
            "\n\nAPPROVED PERSONAL EVIDENCE (each block is source-labelled; only these "
            "facts may be added when they are absent from the master resume):\n"
            + approved_evidence
        )
    return await _complete(
        prompts.TAILOR_RESUME_SYSTEM,
        user_prompt,
        task="tailor_resume",
    )


async def generate_interview_prep_with_langchain(
    job_title: str,
    company_name: str,
    job_description: str,
    resume_text: str,
    achievements: str,
) -> Optional[Dict[str, Any]]:
    result = await _structured(
        prompts.INTERVIEW_PREP_SYSTEM,
        prompts.INTERVIEW_PREP_USER,
        {
            "job_title": job_title,
            "company_name": company_name,
            "job_description": job_description,
            "resume_text": resume_text,
            "achievements": achievements or "none recorded",
        },
        _INTERVIEW_PARSER,
        task="interview_prep",
    )
    return result.model_dump() if isinstance(result, InterviewPrep) else None


async def generate_company_research_with_langchain(
    job_title: str,
    company_name: str,
    job_description: str,
    internet_findings: Optional[List[str]] = None,
) -> Optional[str]:
    findings_block = "\n".join(f"- {finding}" for finding in (internet_findings or []))
    return await _complete(
        prompts.COMPANY_RESEARCH_SYSTEM,
        prompts.COMPANY_RESEARCH_USER.format(
            job_title=job_title,
            company_name=company_name,
            job_description=job_description,
            internet_findings=findings_block or "(none)",
        ),
        task="company_research",
    )


async def generate_followup_email_with_langchain(
    job_title: str, company_name: str, applied_date: str, context: str
) -> Optional[str]:
    return await _complete(
        prompts.FOLLOWUP_EMAIL_SYSTEM,
        prompts.FOLLOWUP_EMAIL_USER.format(
            job_title=job_title,
            company_name=company_name,
            applied_date=applied_date,
            context=context or "no extra context",
        ),
        task="followup_email",
    )
