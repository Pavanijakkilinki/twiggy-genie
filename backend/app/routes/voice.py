"""Authenticated voice transcription routes backed by Groq Whisper."""

from typing import Optional

from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.config import get_settings
from app.models.user import User
from app.routes.deps import get_current_user
from app.schemas.voice import VoiceStatusResponse, VoiceTranscriptionResponse
from app.services.voice_service import is_voice_configured, transcribe_audio_bytes
from app.utils.exceptions import AppError

router = APIRouter(prefix="/api/voice", tags=["Voice STT"])


@router.get("/status", response_model=VoiceStatusResponse)
def get_voice_status() -> VoiceStatusResponse:
    """Return safe configuration metadata for Groq Whisper voice input."""
    settings = get_settings()
    configured = is_voice_configured(settings)
    return VoiceStatusResponse(
        configured=configured,
        provider="groq",
        model=settings.GROQ_WHISPER_MODEL,
        max_upload_mb=settings.VOICE_MAX_UPLOAD_MB,
        max_duration_seconds=settings.VOICE_MAX_DURATION_SECONDS,
        supported_languages=["auto", "en", "te", "hi"],
        message=(
            "Groq Whisper speech-to-text is ready."
            if configured
            else "Voice transcription requires GROQ_API_KEY in backend/.env."
        ),
    )


@router.post("/transcribe", response_model=VoiceTranscriptionResponse)
async def transcribe_voice(
    file: UploadFile = File(...),
    language: Optional[str] = Form(default="auto"),
    duration_seconds: Optional[float] = Form(default=None),
    _current_user: User = Depends(get_current_user),
) -> VoiceTranscriptionResponse:
    """Transcribe an uploaded audio clip purely in memory using Groq Whisper.

    Audio is NEVER saved to disk or logged. Requires a valid customer Bearer JWT.
    """
    settings = get_settings()
    max_bytes = int(settings.VOICE_MAX_UPLOAD_MB) * 1024 * 1024

    try:
        # Read at most max_bytes + 1 so oversized payloads fail fast without exhausting RAM
        audio_bytes = await file.read(max_bytes + 1)
    finally:
        await file.close()

    if len(audio_bytes) > max_bytes:
        raise AppError(
            message=f"Recording exceeds the {settings.VOICE_MAX_UPLOAD_MB} MB upload limit. Please record a shorter message.",
            status_code=413,
            code="AUDIO_TOO_LARGE",
        )

    return await transcribe_audio_bytes(
        audio_bytes=audio_bytes,
        content_type=file.content_type,
        filename=file.filename,
        language=language,
        reported_duration_seconds=duration_seconds,
    )
