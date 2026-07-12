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

    def _build(api_key: str, base_url: str, model: str) -> Any:
        return ChatOpenAI(
            api_key=api_key,
            base_url=base_url,
            model=model,
            temperature=temperature,
            timeout=15,
            max_retries=1,
        )

    if settings.gemini_api_key:
        yield ("gemini", _build(settings.gemini_api_key, settings.gemini_base_url, settings.gemini_model_name))

    if settings.groq_api_key:
        yield ("groq", _build(settings.groq_api_key, settings.groq_base_url, settings.groq_model_name))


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


@trace_workflow("llm-completion")
async def _complete(
    system: str,
    user: str,
    temperature: float = 0,
    history: Sequence[BaseMessage] = (),
) -> Optional[str]:
    """Free-text completion: prompt | llm(+fallbacks) | parser. The system and
    user strings are passed as data, never re-parsed as templates."""

    llm = _failover_llm(temperature)
    if llm is None:
        return None

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", "{system}"),
            MessagesPlaceholder("history", optional=True),
            ("human", "{user}"),
        ]
    )
    chain = prompt | llm | RunnableLambda(_note_provider) | StrOutputParser()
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
    history: Sequence[BaseMessage] = (),
) -> Optional[BaseModel]:
    """Schema-validated completion. The parser both writes the format
    instructions into the prompt and validates the model's reply."""

    llm = _failover_llm(0.0)
    if llm is None:
        return None

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", system),
            MessagesPlaceholder("history", optional=True),
            ("human", user_template),
        ]
    ).partial(format_instructions=parser.get_format_instructions())
    chain = prompt | llm | RunnableLambda(_note_provider) | parser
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
        history=history,
    )
    return result.model_dump() if isinstance(result, ChatIntent) else None


async def generate_resume_insights_with_langchain(
    resume_text: str,
    target_role: Optional[str] = None,
    analysis_type: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    result = await _structured(
        prompts.RESUME_INSIGHTS_SYSTEM,
        prompts.RESUME_INSIGHTS_USER,
        {
            "analysis_focus": prompts.RESUME_ANALYSIS_FOCUS.get(
                analysis_type or "", prompts.RESUME_ANALYSIS_FOCUS_DEFAULT
            ),
            "target_role": target_role or "unspecified",
            "resume_text": resume_text,
        },
        _RESUME_PARSER,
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

    llm = _failover_llm(0.6)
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


async def generate_cover_letter_with_langchain(
    job_title: str,
    company_name: str,
    job_description: str,
    resume_text: str,
    tone: Optional[str] = "professional",
    letter_type: Optional[str] = "application",
) -> Optional[str]:
    return await _complete(
        prompts.COVER_LETTER_SYSTEM,
        prompts.COVER_LETTER_USER.format(
            tone=tone or "professional",
            letter_style=prompts.COVER_LETTER_STYLES.get(
                letter_type or "application", prompts.COVER_LETTER_STYLES["application"]
            ),
            job_title=job_title,
            company_name=company_name,
            job_description=job_description,
            resume_text=resume_text,
        ),
        temperature=0.7,
    )


async def tailor_resume_with_langchain(
    job_title: str,
    company_name: str,
    job_description: str,
    resume_text: str,
) -> Optional[str]:
    """Reword/reorder the master resume for one job. The system prompt forbids
    inventing experience; the caller shows a diff and requires user approval."""
    return await _complete(
        prompts.TAILOR_RESUME_SYSTEM,
        prompts.TAILOR_RESUME_USER.format(
            job_title=job_title,
            company_name=company_name,
            job_description=job_description,
            resume_text=resume_text,
        ),
        temperature=0.3,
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
    )
    return result.model_dump() if isinstance(result, InterviewPrep) else None


async def generate_company_research_with_langchain(
    job_title: str, company_name: str, job_description: str
) -> Optional[str]:
    return await _complete(
        prompts.COMPANY_RESEARCH_SYSTEM,
        prompts.COMPANY_RESEARCH_USER.format(
            job_title=job_title,
            company_name=company_name,
            job_description=job_description,
        ),
        temperature=0.4,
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
        temperature=0.6,
    )
