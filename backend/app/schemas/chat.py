"""Schemas for the AI Genie chat orchestration and persistent history APIs."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ChatMessageInput(BaseModel):
    """Single message turn from the multi-turn conversation history."""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=6000)


class ChatRequest(BaseModel):
    """Payload sent from the frontend to POST /api/chat."""

    message: str = Field(min_length=1, max_length=2000)
    history: List[ChatMessageInput] = Field(default_factory=list, max_length=30)
    conversation_id: Optional[str] = Field(default=None, max_length=40)
    language: Optional[str] = Field(default=None, max_length=20)


class ToolTraceItem(BaseModel):
    """Trace entry showing an MCP tool invoked during a chat turn."""

    tool_name: str
    arguments: Dict[str, Any] = Field(default_factory=dict)
    is_error: bool = False
    result_summary: str = ""


class ChatResponse(BaseModel):
    """Structured reply returned by AI Genie."""

    reply: str
    model: str
    tool_calls: List[ToolTraceItem] = Field(default_factory=list)
    mcp_tools_available: List[str] = Field(default_factory=list)
    cart_updated: bool = False
    order_updated: bool = False
    conversation_id: Optional[str] = None
    conversation_title: Optional[str] = None
    user_message_id: Optional[int] = None
    assistant_message_id: Optional[int] = None
    language_preference: str = "auto"
    detected_language: str = "en"
    provider_used: Optional[str] = None
    fallback_used: bool = False


class ChatStatusResponse(BaseModel):
    """Safe status response (never exposes API keys)."""

    configured: bool
    provider: str = "groq"
    model: str
    fallback_configured: bool = False
    fallback_provider: Optional[str] = None
    mcp_endpoint: str
    message: str


class CreateConversationRequest(BaseModel):
    """Optional custom title and language preference when creating a new conversation."""

    title: Optional[str] = Field(default=None, max_length=120)
    language_preference: Optional[str] = Field(default="auto", max_length=20)


class UpdateConversationLanguageRequest(BaseModel):
    """Update a conversation's saved language preference."""

    language_preference: str = Field(min_length=2, max_length=20)


class ChatMessageResponse(BaseModel):
    """Persisted message returned when restoring conversation history."""

    id: int
    conversation_id: str
    role: str
    content: str
    tool_calls: List[ToolTraceItem] = Field(default_factory=list)
    created_at: datetime


class ConversationSummaryResponse(BaseModel):
    """Compact conversation item shown in the ChatGPT-style history sidebar."""

    id: str
    title: str
    language_preference: str = "auto"
    message_count: int = 0
    last_message_preview: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ConversationDetailResponse(BaseModel):
    """Full conversation with chronological messages."""

    id: str
    title: str
    language_preference: str = "auto"
    created_at: datetime
    updated_at: datetime
    messages: List[ChatMessageResponse] = Field(default_factory=list)
