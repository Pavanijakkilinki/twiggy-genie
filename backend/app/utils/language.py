"""Lightweight deterministic language detection & normalization (en | te | hi | auto)."""

import re
from typing import Literal, Optional

LanguageCode = Literal["en", "te", "hi"]
LanguagePreference = Literal["auto", "en", "te", "hi"]

SUPPORTED_LANGUAGE_PREFERENCES = {"auto", "en", "te", "hi"}
SUPPORTED_LANGUAGES = {"en", "te", "hi"}

LANGUAGE_LABELS = {
    "auto": "Auto Detect",
    "en": "English",
    "te": "Telugu (తెలుగు)",
    "hi": "Hindi (हिन्दी)",
}

# Unicode script blocks for accurate, zero-dependency script detection
_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_ALPHA_RE = re.compile(r"[A-Za-z]")


def normalize_language_preference(value: Optional[str]) -> str:
    """Normalize incoming language preference to: auto | en | te | hi."""
    if not value:
        return "auto"
    lowered = value.strip().lower()
    aliases = {
        "auto": "auto",
        "auto detect": "auto",
        "auto-detect": "auto",
        "en": "en",
        "en-in": "en",
        "en-us": "en",
        "english": "en",
        "te": "te",
        "te-in": "te",
        "telugu": "te",
        "తెలుగు": "te",
        "hi": "hi",
        "hi-in": "hi",
        "hindi": "hi",
        "हिन्दी": "hi",
        "हिंदी": "hi",
    }
    if lowered in aliases:
        return aliases[lowered]
    return "auto"


def detect_language(text: Optional[str], fallback: str = "en") -> LanguageCode:
    """Detect whether text is Telugu (te), Hindi (hi), or English (en).

    Falls back to `fallback` for language-neutral inputs such as IDs ('D0001',
    'ORD-1234') or numbers ('2', '₹300').
    """
    if not text or not text.strip():
        return fallback if fallback in SUPPORTED_LANGUAGES else "en"  # type: ignore[return-value]

    te_count = len(_TELUGU_RE.findall(text))
    hi_count = len(_DEVANAGARI_RE.findall(text))
    latin_count = len(_LATIN_ALPHA_RE.findall(text))

    if te_count > 0 and te_count >= hi_count:
        return "te"
    if hi_count > 0 and hi_count > te_count:
        return "hi"
    if latin_count > 0:
        return "en"
    return fallback if fallback in SUPPORTED_LANGUAGES else "en"  # type: ignore[return-value]


def resolve_response_language(
    preference: str,
    user_message: str,
    previous_assistant_text: Optional[str] = None,
) -> LanguageCode:
    """Choose the target response language based on explicit preference or auto-detection."""
    norm_pref = normalize_language_preference(preference)
    if norm_pref in SUPPORTED_LANGUAGES:
        return norm_pref  # type: ignore[return-value]

    # Maintain previous conversation language if user sends neutral text (e.g., "D0001", "2")
    prev_lang: LanguageCode = "en"
    if previous_assistant_text:
        prev_lang = detect_language(previous_assistant_text, fallback="en")
    return detect_language(user_message, fallback=prev_lang)
