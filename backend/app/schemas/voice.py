"""Schemas for Groq Whisper speech-to-text transcription endpoints."""

from typing import List, Optional

from pydantic import BaseModel, Field


class VoiceStatusResponse(BaseModel):
    """Safe configuration metadata for the voice transcription endpoint (no secrets)."""

    configured: bool
    provider: str = "groq"
    model: str
    max_upload_mb: int
    max_duration_seconds: int
    supported_languages: List[str] = Field(default_factory=lambda: ["auto", "en", "te", "hi"])
    message: str


class VoiceTranscriptionResponse(BaseModel):
    """Transcribed text returned to the frontend composer (never auto-sent)."""

    text: str
    requested_language: str = "auto"
    detected_language: str = "en"
    model: str
    duration_seconds: Optional[float] = None
