"""In-memory Groq Whisper speech-to-text transcription service.

Key guarantees:
- Reuses GROQ_API_KEY from backend environment only (never exposed to frontend).
- Never saves uploaded audio bytes to disk or retains audio after transcription.
- Never logs audio content, API keys, or raw provider secrets.
- Supports English (en), Telugu (te), Hindi (hi), and Auto Detect (mixed speech).
- Filters empty audio, oversized files, unsupported formats, and silence hallucinations.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Dict, Optional, Tuple

import groq
from groq import Groq

from app.config import Settings, get_settings
from app.schemas.voice import VoiceTranscriptionResponse
from app.services.ai_agent_service import _extract_rate_limit_details
from app.services.llm_provider_service import _is_real_key
from app.utils.exceptions import AppError
from app.utils.language import detect_language, normalize_language_preference

logger = logging.getLogger(__name__)

# Map normalized MIME types / extensions to safe synthetic filenames accepted by Groq Whisper
_MIME_TO_EXT: Dict[str, str] = {
    "audio/webm": "webm",
    "video/webm": "webm",
    "audio/ogg": "ogg",
    "application/ogg": "ogg",
    "audio/opus": "ogg",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/mp3": "mp3",
    "audio/mpeg": "mp3",
    "audio/mpga": "mp3",
    "audio/mp4": "m4a",
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/aac": "m4a",
    "audio/flac": "flac",
    "audio/x-flac": "flac",
}

_ALLOWED_EXTENSIONS = {"webm", "ogg", "opus", "wav", "mp3", "mpga", "mpeg", "mp4", "m4a", "flac"}
MIN_AUDIO_BYTES = 256

# Concise domain prompts help Whisper recognize food terms & script cleanly without hallucinating
_DOMAIN_PROMPTS: Dict[str, str] = {
    "auto": (
        "Twiggy Genie food ordering in English, Telugu (తెలుగు), and Hindi (हिन्दी). "
        "Common words: vegetarian, Jain, biryani, masala dosa, idli, paneer, cart, menu, order, "
        "track order, rupees, ₹, R001."
    ),
    "en": (
        "Twiggy Genie Indian English food ordering assistant. "
        "Common terms: vegetarian, Jain, eggetarian, biryani, masala dosa, paneer butter masala, "
        "idli sambar, dal tadka, allergens, peanuts, cart, preview order, rupees, under ₹300, R001."
    ),
    "te": (
        "ట్విగ్గీ జీనీ ఆహార ఆర్డర్ అసిస్టెంట్. తెలుగు మరియు ఇంగ్లీష్ మాటలు: "
        "వెజిటేరియన్, బిర్యానీ, మసాలా దోశ, ఇడ్లీ, పనీర్, మెనూ, కార్ట్, ఆర్డర్, ట్రాక్ ఆర్డర్, "
        "రూపాయల లోపు, రెస్టారెంట్."
    ),
    "hi": (
        "ट्विग्गी जीनी फूड ऑर्डरिंग असिस्टेंट। सामान्य शब्द: "
        "शाकाहारी, बिरयानी, मसाला डोसा, इडली, पनीर, मेन्यू, कार्ट, ऑर्डर, ऑर्डर ट्रैक करें, "
        "रुपये के अंदर, रेस्टोरेंट।"
    ),
}

# Unmistakable YouTube/subtitle hallucinations never spoken in food ordering
_UNCONDITIONAL_HALLUCINATIONS = {
    "thank you for watching",
    "thanks for watching",
    "subtitles by the amara.org community",
    "please subscribe",
    "like and subscribe",
    "mbc",
}

# Short filler phrases only rejected when Whisper also signals probable silence
_SILENCE_GATED_HALLUCINATIONS = {
    "thank you",
    "you",
    "bye",
    ".",
    "...",
}

_WHISPER_LANG_TO_CODE = {
    "english": "en",
    "en": "en",
    "telugu": "te",
    "te": "te",
    "hindi": "hi",
    "hi": "hi",
}

_WS_RE = re.compile(r"\s+")


def is_voice_configured(settings: Optional[Settings] = None) -> bool:
    """Return True if a valid GROQ_API_KEY is available for Whisper transcription."""
    cfg = settings or get_settings()
    return _is_real_key(cfg.GROQ_API_KEY)


def resolve_audio_extension(content_type: Optional[str], filename: Optional[str]) -> str:
    """Validate and resolve a safe audio file extension from MIME type or filename."""
    clean_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if clean_mime in _MIME_TO_EXT:
        return _MIME_TO_EXT[clean_mime]

    if filename and "." in filename:
        ext = filename.rsplit(".", 1)[-1].strip().lower()
        if ext in _ALLOWED_EXTENSIONS:
            return "ogg" if ext == "opus" else ("mp3" if ext in {"mpga", "mpeg"} else ext)

    raise AppError(
        message=(
            "Unsupported audio format. Please record using your browser microphone "
            "(WebM, OGG, WAV, MP3, M4A, or FLAC)."
        ),
        status_code=415,
        code="UNSUPPORTED_AUDIO_FORMAT",
        details={"content_type": clean_mime or "unknown"},
    )


def _normalize_detected_language(raw_lang: Optional[str], text: str, requested: str) -> str:
    """Normalize Whisper's returned language string into en | te | hi."""
    # Prefer actual Unicode script when text clearly contains Telugu or Devanagari
    script_lang = detect_language(text, fallback="")
    if script_lang in {"te", "hi"}:
        return script_lang

    key = (raw_lang or "").strip().lower()
    if key in _WHISPER_LANG_TO_CODE:
        return _WHISPER_LANG_TO_CODE[key]

    if requested in {"en", "te", "hi"}:
        return requested
    return detect_language(text, fallback="en")


def _extract_result_fields(raw_result: Any) -> Tuple[str, Optional[str], Optional[float], Optional[float]]:
    """Extract (text, language, duration, max_no_speech_prob) from Groq Whisper response."""
    if isinstance(raw_result, str):
        return raw_result, None, None, None

    text = getattr(raw_result, "text", None)
    language = getattr(raw_result, "language", None)
    duration = getattr(raw_result, "duration", None)
    segments = getattr(raw_result, "segments", None)

    if isinstance(raw_result, dict):
        text = raw_result.get("text", text)
        language = raw_result.get("language", language)
        duration = raw_result.get("duration", duration)
        segments = raw_result.get("segments", segments)

    avg_no_speech: Optional[float] = None
    if isinstance(segments, list) and segments:
        probs = []
        for seg in segments:
            prob = seg.get("no_speech_prob") if isinstance(seg, dict) else getattr(seg, "no_speech_prob", None)
            if isinstance(prob, (int, float)):
                probs.append(float(prob))
        if probs:
            avg_no_speech = sum(probs) / len(probs)

    dur_val = float(duration) if isinstance(duration, (int, float)) else None
    return str(text or ""), (str(language) if language else None), dur_val, avg_no_speech


def _clean_and_validate_transcript(
    raw_text: str,
    avg_no_speech_prob: Optional[float],
) -> str:
    """Trim whitespace and reject blank or pure-silence Whisper hallucinations."""
    cleaned = _WS_RE.sub(" ", raw_text or "").strip()
    if not cleaned:
        raise AppError(
            message="No clear speech was detected. Please speak closer to the microphone and try again.",
            status_code=400,
            code="NO_SPEECH_DETECTED",
        )

    lowered = cleaned.lower()
    normalized_phrase = lowered.strip(" \t\r\n.,!?।…\"'")
    if normalized_phrase in _UNCONDITIONAL_HALLUCINATIONS:
        raise AppError(
            message="No clear speech was detected. Please speak clearly and try again.",
            status_code=400,
            code="NO_SPEECH_DETECTED",
        )
    if normalized_phrase in _SILENCE_GATED_HALLUCINATIONS and (
        avg_no_speech_prob is None or avg_no_speech_prob >= 0.4
    ):
        raise AppError(
            message="No clear speech was detected. Please speak clearly and try again.",
            status_code=400,
            code="NO_SPEECH_DETECTED",
        )
    if avg_no_speech_prob is not None and avg_no_speech_prob >= 0.92 and len(cleaned.split()) <= 4:
        raise AppError(
            message="No clear speech was detected (mostly background silence). Please try again.",
            status_code=400,
            code="NO_SPEECH_DETECTED",
        )
    return cleaned


def _classify_whisper_error(exc: BaseException) -> AppError:
    """Map Groq Whisper SDK exceptions into safe, user-friendly AppErrors."""
    if isinstance(exc, groq.RateLimitError):
        rl = _extract_rate_limit_details(exc)
        wait_s = rl["retry_after_seconds"]
        unit = "second" if wait_s == 1 else "seconds"
        return AppError(
            message=f"Voice transcription is briefly busy. Please wait {wait_s} {unit} and try again.",
            status_code=429,
            code="VOICE_RATE_LIMITED",
            details=rl,
        )
    if isinstance(exc, groq.APITimeoutError):
        return AppError(
            message="Voice transcription timed out. Please try a shorter recording or type your message.",
            status_code=504,
            code="VOICE_TIMEOUT",
        )
    if isinstance(exc, groq.APIConnectionError):
        return AppError(
            message="Could not reach the transcription service. Check your connection and try again.",
            status_code=502,
            code="VOICE_CONNECTION_ERROR",
        )
    if isinstance(exc, groq.AuthenticationError):
        return AppError(
            message="Voice transcription service authentication failed. Check server configuration.",
            status_code=502,
            code="VOICE_AUTH_ERROR",
        )
    if isinstance(exc, groq.BadRequestError):
        return AppError(
            message="Could not decode the recorded audio. Please try recording again.",
            status_code=400,
            code="INVALID_AUDIO",
        )
    return AppError(
        message="Voice transcription failed temporarily. Please try again or type your message.",
        status_code=502,
        code="VOICE_TRANSCRIPTION_FAILED",
    )


async def transcribe_audio_bytes(
    *,
    audio_bytes: bytes,
    content_type: Optional[str],
    filename: Optional[str],
    language: Optional[str] = "auto",
    reported_duration_seconds: Optional[float] = None,
    groq_client: Optional[Any] = None,
) -> VoiceTranscriptionResponse:
    """Transcribe in-memory audio bytes with Groq Whisper (`whisper-large-v3`)."""
    settings = get_settings()

    if groq_client is None and not is_voice_configured(settings):
        raise AppError(
            message="Voice transcription is not configured yet. Add GROQ_API_KEY to backend/.env and restart the backend.",
            status_code=503,
            code="VOICE_NOT_CONFIGURED",
        )

    max_bytes = int(settings.VOICE_MAX_UPLOAD_MB) * 1024 * 1024
    if not audio_bytes or len(audio_bytes) < MIN_AUDIO_BYTES:
        raise AppError(
            message="Recording was empty or too short. Tap the mic, speak clearly, then tap Stop.",
            status_code=400,
            code="EMPTY_AUDIO",
        )
    if len(audio_bytes) > max_bytes:
        raise AppError(
            message=f"Recording exceeds the {settings.VOICE_MAX_UPLOAD_MB} MB upload limit. Please record a shorter message.",
            status_code=413,
            code="AUDIO_TOO_LARGE",
        )
    if (
        reported_duration_seconds is not None
        and reported_duration_seconds > float(settings.VOICE_MAX_DURATION_SECONDS) + 5.0
    ):
        raise AppError(
            message=f"Recording exceeds the {settings.VOICE_MAX_DURATION_SECONDS}-second limit. Please record a shorter message.",
            status_code=413,
            code="AUDIO_TOO_LONG",
        )

    ext = resolve_audio_extension(content_type, filename)
    synthetic_filename = f"recording.{ext}"
    norm_pref = normalize_language_preference(language)
    prompt = _DOMAIN_PROMPTS.get(norm_pref, _DOMAIN_PROMPTS["auto"])

    req_kwargs: Dict[str, Any] = {
        "file": (synthetic_filename, audio_bytes),
        "model": settings.GROQ_WHISPER_MODEL,
        "response_format": "verbose_json",
        "temperature": 0.0,
        "prompt": prompt,
    }
    # In explicit language mode, guide Whisper directly; in auto mode, omit so Whisper detects!
    if norm_pref in {"en", "te", "hi"}:
        req_kwargs["language"] = norm_pref

    owns_client = groq_client is None
    client = groq_client or Groq(
        api_key=settings.GROQ_API_KEY.strip(),
        timeout=settings.GROQ_WHISPER_TIMEOUT_SECONDS,
        max_retries=0,
    )

    try:
        create_fn = client.audio.transcriptions.create
        raw_result = await asyncio.to_thread(create_fn, **req_kwargs)
    except AppError:
        raise
    except BaseException as exc:
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        logger.error(
            "Groq Whisper transcription error (%s, status=%s, model=%s)",
            type(exc).__name__,
            getattr(exc, "status_code", None),
            settings.GROQ_WHISPER_MODEL,
        )
        raise _classify_whisper_error(exc)
    finally:
        if owns_client and hasattr(client, "close"):
            try:
                client.close()
            except Exception:
                pass

    raw_text, raw_lang, duration, avg_no_speech = _extract_result_fields(raw_result)
    cleaned_text = _clean_and_validate_transcript(raw_text, avg_no_speech)
    detected_code = _normalize_detected_language(raw_lang, cleaned_text, norm_pref)

    return VoiceTranscriptionResponse(
        text=cleaned_text,
        requested_language=norm_pref,
        detected_language=detected_code,
        model=settings.GROQ_WHISPER_MODEL,
        duration_seconds=round(duration, 2) if duration is not None else reported_duration_seconds,
    )
