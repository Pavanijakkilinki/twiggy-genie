"""Integration tests for the Groq Whisper speech-to-text endpoint (/api/voice/*)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import groq
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import get_settings
from app.services.owner_service import seed_demo_owners
from app.services.voice_service import (
    resolve_audio_extension,
    transcribe_audio_bytes,
)
from app.utils.exceptions import AppError
from tests.conftest import get_eval_token, make_auth_header


class _FakeWhisperClient:
    def __init__(self, result: Any) -> None:
        self._result = result
        self.calls: list[dict[str, Any]] = []
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if isinstance(self._result, BaseException):
            raise self._result
        return self._result

    def close(self) -> None:
        pass


_DUMMY_WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 1024


def test_voice_status_never_exposes_api_key(client: TestClient) -> None:
    resp = client.get("/api/voice/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "groq"
    assert body["model"] == "whisper-large-v3"
    assert set(body["supported_languages"]) == {"auto", "en", "te", "hi"}
    assert "api_key" not in str(body).lower()


def test_voice_transcribe_requires_customer_auth(
    client: TestClient, seeded_db: Session
) -> None:
    # Unauthenticated -> 401
    unauth = client.post(
        "/api/voice/transcribe",
        files={"file": ("rec.webm", _DUMMY_WEBM, "audio/webm")},
    )
    assert unauth.status_code == 401

    # Restaurant owner token -> 403
    seed_demo_owners(seeded_db)
    owner_tok = client.post(
        "/api/owner/auth/login",
        json={"email": "owner.r001@twiggygenie.demo", "password": "Owner@123"},
    ).json()["access_token"]
    owner_resp = client.post(
        "/api/voice/transcribe",
        headers=make_auth_header(owner_tok),
        files={"file": ("rec.webm", _DUMMY_WEBM, "audio/webm")},
    )
    assert owner_resp.status_code == 403


def test_voice_transcribe_validates_empty_format_size_and_duration(
    client: TestClient,
) -> None:
    hdr = make_auth_header(get_eval_token(client, diet="veg"))

    # Empty / tiny audio -> 400
    empty = client.post(
        "/api/voice/transcribe",
        headers=hdr,
        files={"file": ("rec.webm", b"tiny", "audio/webm")},
    )
    assert empty.status_code == 400
    assert empty.json()["code"] == "EMPTY_AUDIO"

    # Unsupported MIME / extension -> 415
    bad_fmt = client.post(
        "/api/voice/transcribe",
        headers=hdr,
        files={"file": ("notes.txt", b"x" * 1024, "text/plain")},
    )
    assert bad_fmt.status_code == 415
    assert bad_fmt.json()["code"] == "UNSUPPORTED_AUDIO_FORMAT"

    # Over duration cap -> 413
    too_long = client.post(
        "/api/voice/transcribe",
        headers=hdr,
        data={"duration_seconds": "999"},
        files={"file": ("rec.webm", _DUMMY_WEBM, "audio/webm")},
    )
    assert too_long.status_code == 413
    assert too_long.json()["code"] == "AUDIO_TOO_LONG"

    # Oversized payload -> 413
    settings = get_settings()
    oversized = b"\x00" * (settings.VOICE_MAX_UPLOAD_MB * 1024 * 1024 + 10)
    too_big = client.post(
        "/api/voice/transcribe",
        headers=hdr,
        files={"file": ("rec.webm", oversized, "audio/webm")},
    )
    assert too_big.status_code == 413
    assert too_big.json()["code"] == "AUDIO_TOO_LARGE"


def test_resolve_audio_extension_strips_codecs() -> None:
    assert resolve_audio_extension("audio/webm;codecs=opus", "rec.webm") == "webm"
    assert resolve_audio_extension("audio/ogg; codecs=opus", "clip.ogg") == "ogg"
    assert resolve_audio_extension("audio/mp4", "clip.mp4") == "m4a"
    assert resolve_audio_extension("audio/wav", "clip.wav") == "wav"


def test_whisper_multilingual_languages_and_auto_detect() -> None:
    cases = [
        ("te", "నాకు 300 రూపాయల లోపు వెజిటేరియన్ బిర్యానీ చూపించు.", "telugu", "te", True),
        ("hi", "मुझे 300 रुपये के अंदर शाकाहारी खाना दिखाओ।", "hindi", "hi", True),
        ("en", "Add two masala dosa to my cart.", "english", "en", True),
        ("auto", "నాకు masala dosa కావాలి under 200 rupees", "telugu", "te", False),
    ]
    for requested, text, raw_lang, expected_lang, expect_explicit_lang in cases:
        fake = _FakeWhisperClient(
            {
                "text": text,
                "language": raw_lang,
                "duration": 3.4,
                "segments": [{"no_speech_prob": 0.05}],
            }
        )
        res = asyncio.run(
            transcribe_audio_bytes(
                audio_bytes=_DUMMY_WEBM,
                content_type="audio/webm;codecs=opus",
                filename="../../evil.webm",
                language=requested,
                groq_client=fake,
            )
        )
        assert res.text == text
        assert res.detected_language == expected_lang
        assert res.requested_language == requested
        assert res.model == "whisper-large-v3"
        assert res.duration_seconds == 3.4

        sent = fake.calls[0]
        assert sent["model"] == "whisper-large-v3"
        assert sent["file"][0] == "recording.webm"  # Sanitized synthetic name
        assert sent["response_format"] == "verbose_json"
        if expect_explicit_lang:
            assert sent["language"] == requested
        else:
            assert "language" not in sent


def test_whisper_rejects_silence_hallucinations() -> None:
    for sample, prob in [
        ("Thank you.", 0.88),
        ("Thank you for watching!", 0.6),
    ]:
        fake = _FakeWhisperClient(
            {
                "text": sample,
                "language": "english",
                "duration": 1.2,
                "segments": [{"no_speech_prob": prob}],
            }
        )
        with pytest.raises(AppError) as exc_info:
            asyncio.run(
                transcribe_audio_bytes(
                    audio_bytes=_DUMMY_WEBM,
                    content_type="audio/webm",
                    filename="rec.webm",
                    language="auto",
                    groq_client=fake,
                )
            )
        assert exc_info.value.status_code == 400
        assert exc_info.value.code == "NO_SPEECH_DETECTED"


def test_whisper_error_handling_and_no_disk_retention(
    client: TestClient, monkeypatch, tmp_path: Path
) -> None:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/audio/transcriptions")

    # Rate limit -> 429
    with pytest.raises(AppError) as rl_exc:
        asyncio.run(
            transcribe_audio_bytes(
                audio_bytes=_DUMMY_WEBM,
                content_type="audio/webm",
                filename="rec.webm",
                groq_client=_FakeWhisperClient(
                    groq.RateLimitError(
                        "limit",
                        response=httpx.Response(429, request=req, headers={"retry-after": "6"}),
                        body=None,
                    )
                ),
            )
        )
    assert rl_exc.value.status_code == 429
    assert rl_exc.value.details["retry_after_seconds"] == 6

    # Timeout -> 504
    with pytest.raises(AppError) as to_exc:
        asyncio.run(
            transcribe_audio_bytes(
                audio_bytes=_DUMMY_WEBM,
                content_type="audio/webm",
                filename="rec.webm",
                groq_client=_FakeWhisperClient(groq.APITimeoutError(request=req)),
            )
        )
    assert to_exc.value.status_code == 504

    # Connection error -> 502
    with pytest.raises(AppError) as conn_exc:
        asyncio.run(
            transcribe_audio_bytes(
                audio_bytes=_DUMMY_WEBM,
                content_type="audio/webm",
                filename="rec.webm",
                groq_client=_FakeWhisperClient(groq.APIConnectionError(request=req)),
            )
        )
    assert conn_exc.value.status_code == 502

    # Missing GROQ_API_KEY -> 503
    settings = get_settings()
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    hdr = make_auth_header(get_eval_token(client, diet="veg"))
    resp = client.post(
        "/api/voice/transcribe",
        headers=hdr,
        files={"file": ("rec.webm", _DUMMY_WEBM, "audio/webm")},
    )
    assert resp.status_code == 503
    assert resp.json()["code"] == "VOICE_NOT_CONFIGURED"

    # Confirm no uploaded recording files written inside backend directory
    backend_dir = Path(__file__).resolve().parent.parent
    stray = list(backend_dir.glob("recording.*"))
    assert stray == []
