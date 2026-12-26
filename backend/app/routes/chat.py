"""Authenticated AI Genie chat and persistent conversation-history routes."""

import os
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models.user import User
from app.routes.deps import bearer_scheme, get_current_user
from app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ChatStatusResponse,
    ConversationDetailResponse,
    ConversationSummaryResponse,
    CreateConversationRequest,
    UpdateConversationLanguageRequest,
)
from app.schemas.common import MessageResponse
from app.services.ai_agent_service import (
    MAX_HISTORY_TURNS,
    is_groq_configured,
    run_ai_genie_chat,
)
from app.services.llm_provider_service import is_fallback_configured
from app.services.chat_history_service import (
    append_message_pair,
    create_conversation,
    delete_conversation,
    ensure_conversation_for_chat,
    get_conversation_detail,
    list_conversations,
    load_llm_history,
    update_conversation_language,
)
from app.utils.exceptions import AppError
from app.utils.language import normalize_language_preference

router = APIRouter(prefix="/api/chat", tags=["AI Genie"])


def _normalize_mcp_url(url: str) -> str:
    """Normalize an MCP endpoint URL without trailing slash on /mcp/."""
    cleaned = (url or "").strip()
    if cleaned.endswith("/mcp/"):
        cleaned = cleaned[:-1]
    return cleaned


def resolve_mcp_url(request: Request) -> str:
    """Resolve the exact MCP endpoint URL without triggering proxy HTTP 301 redirects.

    Priority:
    1. If MCP_SERVER_URL is explicitly configured to a non-default value, use it
       (normalized so /mcp/ becomes /mcp).
    2. When running inside Railway (RAILWAY_PUBLIC_DOMAIN set), call the local
       loopback Uvicorn listener (http://127.0.0.1:$PORT/mcp) to bypass edge TLS
       redirects and external network hops.
    3. Otherwise derive from request.base_url, honoring X-Forwarded-Proto so HTTPS
       reverse proxies never downgrade the self-call to http:// (which causes 301).
    """
    settings = get_settings()
    configured = _normalize_mcp_url(settings.MCP_SERVER_URL)
    if configured and configured != "http://127.0.0.1:8000/mcp":
        return configured

    if settings.RAILWAY_PUBLIC_DOMAIN.strip():
        port = os.environ.get("PORT", "").strip()
        if port.isdigit():
            return f"http://127.0.0.1:{port}/mcp"
        domain = settings._normalize_host(settings.RAILWAY_PUBLIC_DOMAIN)
        if domain:
            return f"https://{domain}/mcp"

    base_url = str(request.base_url).rstrip("/")
    forwarded_proto = (request.headers.get("x-forwarded-proto") or "").split(",", 1)[0].strip().lower()
    if forwarded_proto == "https" and base_url.startswith("http://"):
        base_url = "https://" + base_url[len("http://") :]
    return _normalize_mcp_url(f"{base_url}/mcp")


@router.get("/status", response_model=ChatStatusResponse)
def get_chat_status() -> ChatStatusResponse:
    """Return AI Genie configuration status without exposing any API keys."""
    settings = get_settings()
    configured = is_groq_configured()
    fb_configured, fb_label = is_fallback_configured(settings)
    return ChatStatusResponse(
        configured=configured,
        provider="groq",
        model=settings.GROQ_MODEL,
        fallback_configured=fb_configured,
        fallback_provider=fb_label,
        mcp_endpoint=settings.MCP_SERVER_URL,
        message=(
            "AI Genie is ready to help you order food."
            if configured
            else "AI Genie is temporarily unavailable until an AI provider key is configured."
        ),
    )


@router.get("/conversations", response_model=List[ConversationSummaryResponse])
def get_my_conversations(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ConversationSummaryResponse]:
    """List all saved conversations belonging strictly to the authenticated user."""
    return list_conversations(db, current_user)


@router.post(
    "/conversations",
    response_model=ConversationSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
def start_new_conversation(
    payload: Optional[CreateConversationRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    """Create a fresh empty conversation for the authenticated user."""
    title = payload.title if payload else None
    lang_pref = payload.language_preference if payload and payload.language_preference else "auto"
    conv = create_conversation(db, current_user, title=title, language_preference=lang_pref)
    return ConversationSummaryResponse(
        id=conv.id,
        title=conv.title,
        language_preference=conv.language_preference,
        message_count=0,
        last_message_preview=None,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.patch("/conversations/{conversation_id}/language", response_model=ConversationSummaryResponse)
def set_conversation_language(
    conversation_id: str,
    payload: UpdateConversationLanguageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationSummaryResponse:
    """Update and persist the language preference for an owned conversation."""
    conv = update_conversation_language(
        db, current_user, conversation_id, payload.language_preference
    )
    return ConversationSummaryResponse(
        id=conv.id,
        title=conv.title,
        language_preference=conv.language_preference,
        message_count=0,
        last_message_preview=None,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailResponse)
def get_my_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConversationDetailResponse:
    """Retrieve a specific conversation and its chronological messages."""
    return get_conversation_detail(db, current_user, conversation_id)


@router.delete("/conversations/{conversation_id}", response_model=MessageResponse)
def remove_my_conversation(
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete a conversation belonging strictly to the authenticated user."""
    delete_conversation(db, current_user, conversation_id)
    return MessageResponse(message="Conversation deleted.")


@router.post("", response_model=ChatResponse)
async def chat_with_genie(
    payload: ChatRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Send a message to AI Genie, persist both turns in SQLite, and return the reply.

    - If `conversation_id` is provided, verifies ownership (404 if not owned) and
      continues from persisted history stored in SQLite.
    - If `conversation_id` is omitted, creates a new conversation automatically.
    - Persists messages ONLY after a successful reply so 429/errors never create
      duplicate or broken turns in history.
    """
    if not credentials or not credentials.credentials:
        raise AppError(
            message="Authentication required. Provide a valid Bearer token.",
            status_code=401,
            code="NOT_AUTHENTICATED",
        )

    mcp_url = resolve_mcp_url(request)

    # Load or create conversation before calling Groq so unauthorized IDs fail fast with 404.
    conv = ensure_conversation_for_chat(db, current_user, payload.conversation_id)

    # Persist updated language preference if explicitly provided by the UI
    if payload.language is not None:
        new_pref = normalize_language_preference(payload.language)
        if conv.language_preference != new_pref:
            conv.language_preference = new_pref
            db.commit()
            db.refresh(conv)

    effective_lang_pref = conv.language_preference or "auto"

    # Always prefer persisted DB history when continuing an existing conversation so
    # multi-turn context survives page refresh, navigation, and logout/login.
    db_history = load_llm_history(db, conv, limit=MAX_HISTORY_TURNS)
    effective_history = db_history if db_history else payload.history

    response = await run_ai_genie_chat(
        user=current_user,
        bearer_token=credentials.credentials,
        message=payload.message,
        history=effective_history,
        language_preference=effective_lang_pref,
        mcp_url=mcp_url,
    )

    user_msg, assistant_msg = append_message_pair(
        db=db,
        conversation=conv,
        user_text=payload.message,
        assistant_text=response.reply,
        tool_calls=response.tool_calls,
    )

    response.conversation_id = conv.id
    response.conversation_title = conv.title
    response.user_message_id = user_msg.id
    response.assistant_message_id = assistant_msg.id
    response.language_preference = effective_lang_pref
    return response
