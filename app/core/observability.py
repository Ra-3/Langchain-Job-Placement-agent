from __future__ import annotations

import contextvars
import inspect
from collections.abc import Callable
from functools import wraps
from typing import Any, TypeVar, cast

from app.core.config import settings

F = TypeVar("F", bound=Callable[..., Any])

_CURRENT_USER_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "observability_user_id", default=None
)

_TRACE_INPUT_FIELDS = (
    "message",
    "text",
    "role",
    "location",
    "experience",
    "target_role",
    "tone",
    "job_title",
    "company_name",
)
_TRACE_OUTPUT_FIELDS = ("status", "route", "reply", "message")


def set_observability_user(user_id: str | None) -> None:
    """Record the authenticated subject so traces can be attributed to a user."""

    _CURRENT_USER_ID.set(user_id)


def _session_id_from_args(args: tuple[Any, ...]) -> str | None:
    if not args:
        return None
    first = args[0]
    if isinstance(first, str):
        return first
    session_id = getattr(first, "session_id", None)
    return session_id if isinstance(session_id, str) else None


def _request_payload(request: Any) -> dict[str, Any] | None:
    if hasattr(request, "model_dump"):
        return request.model_dump()
    if hasattr(request, "dict"):
        return request.dict()
    return None


def _concise_trace_input(args: tuple[Any, ...]) -> dict[str, Any] | None:
    """Trace-level input: the fields worth filtering by, never full resume bodies
    or memory dumps (those stay on the nested generation spans)."""

    if not args:
        return None
    request = args[0]

    # Positional (session_id, filename, content) shape used by uploads. Always
    # return a dict here - falling back to observe's default would put the raw
    # file bytes into the trace input.
    if request is None or isinstance(request, str):
        data: dict[str, Any] = {"session_id": request}
        if len(args) > 1 and isinstance(args[1], str):
            data["filename"] = args[1]
        return data

    payload = _request_payload(request)
    if payload is None:
        return None

    data = {}
    for key in ("session_id", *_TRACE_INPUT_FIELDS):
        value = payload.get(key)
        if isinstance(value, (str, int, float, bool)) and value != "":
            data[key] = value
    resume_text = payload.get("resume_text")
    if isinstance(resume_text, str) and resume_text:
        data["resume_chars"] = len(resume_text)
    job = payload.get("job")
    if isinstance(job, dict) and job.get("title"):
        data["job"] = f"{job.get('title')} at {job.get('company') or 'unknown company'}"
    # Request models can carry large free-text fields; never fall back to raw args.
    return data


def _concise_trace_output(response: Any) -> dict[str, Any] | None:
    payload = _request_payload(response)
    if payload is None:
        return None

    data: dict[str, Any] = {
        key: payload[key]
        for key in _TRACE_OUTPUT_FIELDS
        if isinstance(payload.get(key), str)
    }
    jobs = payload.get("jobs")
    if isinstance(jobs, list):
        data["jobs_returned"] = len(jobs)
    for key in ("extracted_skills", "skill_gaps", "improvement_suggestions"):
        value = payload.get(key)
        if isinstance(value, list) and value:
            data[key] = value
    cover_letter = payload.get("cover_letter")
    if isinstance(cover_letter, str) and cover_letter:
        data["cover_letter_chars"] = len(cover_letter)
    characters = payload.get("characters")
    if isinstance(characters, int) and characters:
        data["characters"] = characters
    return data or None


def trace_workflow(name: str, *, as_type: str = "chain", trace_io: bool = False) -> Callable[[F], F]:
    """Trace a workflow when Langfuse is configured, otherwise leave it untouched.

    With trace_io=True the wrapped function is treated as a request handler:
    the trace gets session_id/user_id attribution and concise input/output
    derived from the request/response models.
    """

    def decorator(function: F) -> F:
        if not settings.langfuse_enabled:
            return function

        try:
            from langfuse import get_client, observe, propagate_attributes
        except ImportError:
            return function

        if not trace_io:
            return cast(F, observe(name=name, as_type=as_type)(function))

        def _finalize(args: tuple[Any, ...], response: Any) -> None:
            try:
                # Attach concise, filterable I/O to the current span. (Trace-level
                # set_current_trace_io is deprecated in newer Langfuse.)
                get_client().update_current_span(
                    input=_concise_trace_input(args),
                    output=_concise_trace_output(response),
                )
            except Exception:
                # Observability must never break the request path.
                pass

        if inspect.iscoroutinefunction(function):

            @wraps(function)
            async def inner(*args: Any, **kwargs: Any) -> Any:
                with propagate_attributes(
                    session_id=_session_id_from_args(args),
                    user_id=_CURRENT_USER_ID.get(),
                ):
                    response = await function(*args, **kwargs)
                _finalize(args, response)
                return response

        else:

            @wraps(function)
            def inner(*args: Any, **kwargs: Any) -> Any:
                with propagate_attributes(
                    session_id=_session_id_from_args(args),
                    user_id=_CURRENT_USER_ID.get(),
                ):
                    response = function(*args, **kwargs)
                _finalize(args, response)
                return response

        return cast(F, observe(name=name, as_type=as_type)(inner))

    return decorator


def annotate_current_span(**fields: Any) -> None:
    """Attach metadata/output to the active span; no-op when tracing is off."""

    if not settings.langfuse_enabled:
        return
    try:
        from langfuse import get_client

        get_client().update_current_span(**fields)
    except Exception:
        return


def flush_langfuse() -> None:
    """Flush queued observations during application shutdown."""

    if not settings.langfuse_enabled:
        return

    try:
        from langfuse import get_client

        get_client().shutdown()
    except Exception:
        # Observability must never prevent a clean API shutdown.
        return
