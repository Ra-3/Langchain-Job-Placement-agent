import json

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import StreamingResponse
from app.core.auth import require_auth
from app.schemas import (
    ChatRequest,
    ChatResponse,
    CompanyIntelRequest,
    CompanyIntelResponse,
    CompanySuggestRequest,
    CompanySuggestResponse,
    DocumentExtractResponse,
    HealthResponse,
    JobSearchRequest,
    JobSearchResponse,
    MemoryResponse,
    ResumeAnalysisRequest,
    ResumeAnalysisResponse,
    ResumeUploadResponse,
    CoverLetterRefineRequest,
    CoverLetterRequest,
    CoverLetterResponse,
)
from app.services.agent_service import (
    extract_document_text,
    extract_resume_upload,
    get_session_memory,
    reset_session_memory,
    handle_chat,
    stream_chat,
    search_jobs,
    analyze_resume,
    generate_cover_letter,
    refine_cover_letter,
    research_company,
)
from app.clients.langchain_client import cover_letter_controls
from app.services import company_service
from app.api.personal_routes import personal_router

api_router = APIRouter(tags=["agent"])
api_router.include_router(personal_router)


@api_router.get("/health", response_model=HealthResponse, tags=["health"])
async def health_endpoint():
    return HealthResponse()


@api_router.get("/auth/session", tags=["auth"])
async def auth_session_endpoint(claims: dict = Depends(require_auth)):
    return {"status": "ok", "subject": claims.get("sub"), "auth_disabled": claims.get("auth_disabled", False)}


@api_router.get("/sessions/{session_id}/memory", response_model=MemoryResponse)
async def session_memory_endpoint(session_id: str, _claims: dict = Depends(require_auth)):
    return MemoryResponse(session_id=session_id, memory=get_session_memory(session_id))


@api_router.delete("/sessions/{session_id}/memory", response_model=MemoryResponse)
async def reset_session_memory_endpoint(session_id: str, _claims: dict = Depends(require_auth)):
    return MemoryResponse(session_id=session_id, memory=reset_session_memory(session_id))


@api_router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest, _claims: dict = Depends(require_auth)):
    return await handle_chat(request)


@api_router.post("/chat/stream")
async def chat_stream_endpoint(request: ChatRequest, _claims: dict = Depends(require_auth)):
    """Server-sent events: meta -> token(s) -> done. Career advice streams
    real LLM tokens; other routes emit their reply in one chunk."""

    async def event_source():
        async for event in stream_chat(request):
            payload = json.dumps(event["data"], ensure_ascii=False)
            yield f"event: {event['event']}\ndata: {payload}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@api_router.post("/jobs/search", response_model=JobSearchResponse)
async def job_search_endpoint(request: JobSearchRequest, _claims: dict = Depends(require_auth)):
    return await search_jobs(request)


@api_router.post("/resume/upload", response_model=ResumeUploadResponse)
async def resume_upload_endpoint(
    file: UploadFile = File(...),
    session_id: str | None = Form(None),
    clear_memory: bool = Form(False),
    _claims: dict = Depends(require_auth),
):
    content = await file.read()
    return await extract_resume_upload(
        session_id,
        file.filename or "resume",
        content,
        clear_memory=clear_memory,
    )


@api_router.post("/documents/extract", response_model=DocumentExtractResponse)
async def document_extract_endpoint(
    file: UploadFile = File(...),
    _claims: dict = Depends(require_auth),
):
    """Extract text from an uploaded resume or job description without
    touching any session memory (used by the cover-letter studio)."""
    content = await file.read()
    return await extract_document_text(file.filename or "document", content)


@api_router.post("/resume/analyze", response_model=ResumeAnalysisResponse)
async def resume_analysis_endpoint(request: ResumeAnalysisRequest, _claims: dict = Depends(require_auth)):
    return await analyze_resume(request)


@api_router.post("/cover-letter", response_model=CoverLetterResponse)
async def cover_letter_endpoint(request: CoverLetterRequest, _claims: dict = Depends(require_auth)):
    return await generate_cover_letter(request)


@api_router.post("/cover-letter/generate", response_model=CoverLetterResponse)
async def cover_letter_generate_endpoint(request: CoverLetterRequest, _claims: dict = Depends(require_auth)):
    return await generate_cover_letter(request)


@api_router.post("/cover-letter/refine", response_model=CoverLetterResponse)
async def cover_letter_refine_endpoint(request: CoverLetterRefineRequest, _claims: dict = Depends(require_auth)):
    """Floating letter chat: apply one instruction to the current draft."""
    return await refine_cover_letter(request)


@api_router.get("/cover-letter/controls")
async def cover_letter_controls_endpoint(_claims: dict = Depends(require_auth)):
    """The auto-selected prompt and temperature, so the studio popup can show
    real defaults and let the user override them."""
    return cover_letter_controls()


@api_router.post("/company/suggest", response_model=CompanySuggestResponse)
async def company_suggest_endpoint(request: CompanySuggestRequest, _claims: dict = Depends(require_auth)):
    """Best-suited official company name for what the user typed. The UI must
    let the user accept or reject it - suggestions can be wrong."""
    result = await company_service.suggest_company(request.query, request.role)
    return CompanySuggestResponse(**result)


@api_router.post("/company/intel", response_model=CompanyIntelResponse)
async def company_intel_endpoint(request: CompanyIntelRequest, _claims: dict = Depends(require_auth)):
    """On-demand company research (live findings + LLM brief), session-cached."""
    return await research_company(request)
