"""Persistent chat conversation & message service scoped strictly to each user."""

from __future__ import annotations

import re
import secrets
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.chat import ChatConversation, ChatMessage
from app.models.user import User
from app.schemas.chat import (
    ChatMessageInput,
    ChatMessageResponse,
    ConversationDetailResponse,
    ConversationSummaryResponse,
    ToolTraceItem,
)
from app.utils.exceptions import AppError
from app.utils.language import normalize_language_preference
from app.utils.security import ensure_utc, utc_now

DEFAULT_CHAT_TITLE = "New Chat"
MAX_TITLE_LENGTH = 60

# Defensive redaction so API keys or Bearer tokens are NEVER persisted in chat history.
_BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_GROQ_KEY_RE = re.compile(r"\bgsk_[A-Za-z0-9]{16,}\b")


def redact_sensitive_text(text: str) -> str:
    """Strip any accidental API keys or Bearer JWT tokens before saving chat history."""
    if not text:
        return ""
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", text)
    cleaned = _GROQ_KEY_RE.sub("[REDACTED_API_KEY]", cleaned)
    return cleaned


def _sanitize_tool_trace(tool_calls: List[ToolTraceItem]) -> List[Dict[str, Any]]:
    """Serialize tool traces without storing secrets or raw auth tokens."""
    sanitized: List[Dict[str, Any]] = []
    for tc in tool_calls:
        raw_dump = tc.model_dump() if hasattr(tc, "model_dump") else dict(tc)
        safe_args: Dict[str, Any] = {}
        for k, v in (raw_dump.get("arguments") or {}).items():
            if any(secret in str(k).lower() for secret in ("token", "key", "password", "auth", "secret")):
                safe_args[k] = "[REDACTED]"
            elif isinstance(v, str):
                safe_args[k] = redact_sensitive_text(v)
            else:
                safe_args[k] = v
        sanitized.append(
            {
                "tool_name": str(raw_dump.get("tool_name", "")),
                "arguments": safe_args,
                "is_error": bool(raw_dump.get("is_error", False)),
                "result_summary": redact_sensitive_text(str(raw_dump.get("result_summary", ""))),
            }
        )
    return sanitized


def derive_conversation_title(first_message: str) -> str:
    """Build a concise ChatGPT-style conversation title from the first user message."""
    cleaned = " ".join((first_message or "").strip().split())
    cleaned = redact_sensitive_text(cleaned)
    if not cleaned:
        return DEFAULT_CHAT_TITLE
    if len(cleaned) <= MAX_TITLE_LENGTH:
        return cleaned
    return cleaned[: MAX_TITLE_LENGTH - 1].rstrip() + "…"


def _get_owned_conversation_or_404(
    db: Session, user: User, conversation_id: str
) -> ChatConversation:
    """Fetch a conversation strictly owned by user.id, or raise 404."""
    conv = db.scalar(
        select(ChatConversation).where(
            ChatConversation.id == conversation_id.strip(),
            ChatConversation.user_id == user.id,
        )
    )
    if not conv:
        raise AppError(
            message=f"Conversation '{conversation_id}' not found.",
            status_code=404,
            code="CONVERSATION_NOT_FOUND",
        )
    return conv


def _serialize_message(msg: ChatMessage) -> ChatMessageResponse:
    """Serialize a persisted ChatMessage ORM row."""
    raw_traces = msg.tool_calls or []
    traces = [ToolTraceItem(**tc) for tc in raw_traces if isinstance(tc, dict)]
    return ChatMessageResponse(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        tool_calls=traces,
        created_at=ensure_utc(msg.created_at),
    )


def create_conversation(
    db: Session,
    user: User,
    title: Optional[str] = None,
    language_preference: str = "auto",
) -> ChatConversation:
    """Create a fresh persistent conversation owned by the authenticated user."""
    now = utc_now()
    conv = ChatConversation(
        id=f"CONV-{secrets.token_hex(6).upper()}",
        user_id=user.id,
        title=derive_conversation_title(title) if title and title.strip() else DEFAULT_CHAT_TITLE,
        language_preference=normalize_language_preference(language_preference),
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return conv


def update_conversation_language(
    db: Session, user: User, conversation_id: str, language_preference: str
) -> ChatConversation:
    """Persist the user's selected language preference on an owned conversation."""
    conv = _get_owned_conversation_or_404(db, user, conversation_id)
    conv.language_preference = normalize_language_preference(language_preference)
    db.commit()
    db.refresh(conv)
    return conv


def list_conversations(db: Session, user: User) -> List[ConversationSummaryResponse]:
    """List all conversations belonging strictly to the authenticated user (newest first)."""
    convs = db.scalars(
        select(ChatConversation)
        .where(ChatConversation.user_id == user.id)
        .order_by(ChatConversation.updated_at.desc(), ChatConversation.created_at.desc())
    ).all()

    results: List[ConversationSummaryResponse] = []
    for conv in convs:
        msg_count = db.scalar(
            select(func.count(ChatMessage.id)).where(
                ChatMessage.conversation_id == conv.id
            )
        ) or 0
        last_msg = db.scalar(
            select(ChatMessage)
            .where(ChatMessage.conversation_id == conv.id)
            .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
            .limit(1)
        )
        preview = None
        if last_msg is not None:
            compact = " ".join(last_msg.content.split())
            preview = compact[:80] + ("…" if len(compact) > 80 else "")

        results.append(
            ConversationSummaryResponse(
                id=conv.id,
                title=conv.title,
                language_preference=conv.language_preference or "auto",
                message_count=int(msg_count),
                last_message_preview=preview,
                created_at=ensure_utc(conv.created_at),
                updated_at=ensure_utc(conv.updated_at),
            )
        )
    return results


def get_conversation_detail(
    db: Session, user: User, conversation_id: str
) -> ConversationDetailResponse:
    """Return a conversation and all of its messages in strict chronological order."""
    conv = _get_owned_conversation_or_404(db, user, conversation_id)
    msgs = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conv.id)
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
    ).all()
    return ConversationDetailResponse(
        id=conv.id,
        title=conv.title,
        language_preference=conv.language_preference or "auto",
        created_at=ensure_utc(conv.created_at),
        updated_at=ensure_utc(conv.updated_at),
        messages=[_serialize_message(m) for m in msgs],
    )


def delete_conversation(db: Session, user: User, conversation_id: str) -> None:
    """Delete a conversation owned by the authenticated user and all its messages."""
    conv = _get_owned_conversation_or_404(db, user, conversation_id)
    db.delete(conv)
    db.commit()


def ensure_conversation_for_chat(
    db: Session, user: User, conversation_id: Optional[str]
) -> ChatConversation:
    """Load an existing user-owned conversation, or create a new one if omitted."""
    if conversation_id and conversation_id.strip():
        return _get_owned_conversation_or_404(db, user, conversation_id)
    return create_conversation(db, user)


def load_llm_history(
    db: Session, conversation: ChatConversation, limit: int = 10
) -> List[ChatMessageInput]:
    """Load the most recent persisted turns in chronological order for multi-turn context."""
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.conversation_id == conversation.id)
        .order_by(ChatMessage.created_at.desc(), ChatMessage.id.desc())
        .limit(limit)
    ).all()
    rows = list(reversed(rows))
    return [
        ChatMessageInput(role=r.role, content=r.content[:6000])
        for r in rows
        if r.role in {"user", "assistant"} and r.content.strip()
    ]


def append_message_pair(
    db: Session,
    conversation: ChatConversation,
    user_text: str,
    assistant_text: str,
    tool_calls: List[ToolTraceItem],
) -> Tuple[ChatMessage, ChatMessage]:
    """Persist a completed (user, assistant) turn atomically without duplicates."""
    now = utc_now()
    safe_user_text = redact_sensitive_text(user_text.strip())
    safe_assistant_text = redact_sensitive_text(assistant_text.strip())
    safe_traces = _sanitize_tool_trace(tool_calls)

    # Set conversation title from the first real user message
    existing_user_count = db.scalar(
        select(func.count(ChatMessage.id)).where(
            ChatMessage.conversation_id == conversation.id,
            ChatMessage.role == "user",
        )
    ) or 0
    if existing_user_count == 0 and (
        not conversation.title or conversation.title == DEFAULT_CHAT_TITLE
    ):
        conversation.title = derive_conversation_title(safe_user_text)

    user_msg = ChatMessage(
        conversation_id=conversation.id,
        role="user",
        content=safe_user_text,
        tool_calls=[],
        created_at=now,
    )
    assistant_msg = ChatMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=safe_assistant_text,
        tool_calls=safe_traces,
        created_at=now,
    )
    db.add(user_msg)
    db.flush()  # Guarantees user_msg.id < assistant_msg.id chronologically
    db.add(assistant_msg)
    conversation.updated_at = now
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)
    db.refresh(conversation)
    return user_msg, assistant_msg
