"""Tests for multilingual detection (en/te/hi), language persistence, and order-tracking prompts."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.models.user import User
from app.schemas.chat import ChatResponse
from app.services.ai_agent_service import build_system_prompt
from app.utils.language import (
    detect_language,
    normalize_language_preference,
    resolve_response_language,
)
from tests.conftest import get_eval_token, make_auth_header


def test_detect_language_english_telugu_hindi_and_neutral() -> None:
    assert detect_language("Find vegetarian restaurants under ₹300.") == "en"
    assert detect_language("నాకు 300 రూపాయల లోపు వెజిటేరియన్ రెస్టారెంట్లు చూపించు.") == "te"
    assert detect_language("నా ఆర్డర్ ఎక్కడ ఉంది?") == "te"
    assert detect_language("मुझे 300 रुपये के अंदर शाकाहारी रेस्टोरेंट दिखाओ।") == "hi"
    assert detect_language("मेरा ऑर्डर कहाँ है?") == "hi"
    # Neutral digits / symbols inherit fallback
    assert detect_language("₹300", fallback="te") == "te"
    assert detect_language("2", fallback="hi") == "hi"


def test_normalize_and_resolve_language_preference() -> None:
    assert normalize_language_preference("తెలుగు") == "te"
    assert normalize_language_preference("हिन्दी") == "hi"
    assert normalize_language_preference("English") == "en"
    assert normalize_language_preference("unknown") == "auto"

    # Manual selection overrides auto-detection
    assert resolve_response_language("te", "Find veg food") == "te"
    assert resolve_response_language("hi", "Where is my order?") == "hi"
    assert resolve_response_language("en", "నా ఆర్డర్ ఎక్కడ ఉంది?") == "en"

    # Auto detect follows message language and retains previous turn for neutral text
    assert resolve_response_language("auto", "నా ఆర్డర్ ఎక్కడ ఉంది?") == "te"
    assert resolve_response_language("auto", "₹200", previous_assistant_text="మీ ఆర్డర్ సిద్ధమవుతోంది") == "te"
    assert resolve_response_language("auto", "मेरा खाना कब आएगा?") == "hi"


def test_multilingual_prompt_preserves_db_values_and_track_order() -> None:
    dummy_user = User(
        name="Test",
        email="t@example.com",
        hashed_password="h",
        city="Bengaluru",
        delivery_address="MG Road",
        diet="veg",
        allergens=["peanut"],
        default_budget=400.0,
    )
    te_prompt = build_system_prompt(dummy_user, target_language="te", language_preference="te")
    assert "Telugu" in te_prompt
    assert "NEVER translate restaurant names, dish names" in te_prompt
    assert "track_order" in te_prompt
    assert "simulated" in te_prompt.lower()

    hi_prompt = build_system_prompt(dummy_user, target_language="hi", language_preference="auto")
    assert "Hindi" in hi_prompt
    assert "ORD-" in hi_prompt


def test_conversation_language_persistence_and_isolation(
    client: TestClient, monkeypatch
) -> None:
    captured_langs: list[str] = []

    async def _fake_chat(**kwargs):
        captured_langs.append(kwargs["language_preference"])
        return ChatResponse(
            reply="మీ ₹300 బడ్జెట్‌లో అందుబాటులో ఉన్న రెస్టారెంట్లు ఇవి.",
            model="openai/gpt-oss-120b",
            tool_calls=[],
            mcp_tools_available=["track_order"],
            language_preference=kwargs["language_preference"],
            detected_language="te",
        )

    monkeypatch.setattr("app.routes.chat.run_ai_genie_chat", _fake_chat)

    tok_a = get_eval_token(client, diet="veg", city="Bengaluru", budget=400)
    tok_b = get_eval_token(client, diet="veg", city="Mumbai", budget=400)
    hdr_a = make_auth_header(tok_a)
    hdr_b = make_auth_header(tok_b)

    # Create Telugu conversation
    created = client.post(
        "/api/chat/conversations",
        headers=hdr_a,
        json={"language_preference": "te"},
    )
    assert created.status_code == 201
    cid = created.json()["id"]
    assert created.json()["language_preference"] == "te"

    # Send message -> persists Telugu text and language
    sent = client.post(
        "/api/chat",
        headers=hdr_a,
        json={
            "message": "నాకు 300 రూపాయల లోపు వెజిటేరియన్ రెస్టారెంట్లు చూపించు.",
            "conversation_id": cid,
        },
    )
    assert sent.status_code == 200
    assert sent.json()["language_preference"] == "te"
    assert sent.json()["detected_language"] == "te"
    assert captured_langs[-1] == "te"

    # Switch conversation language to Hindi and verify persistence on reload
    patched = client.patch(
        f"/api/chat/conversations/{cid}/language",
        headers=hdr_a,
        json={"language_preference": "hi"},
    )
    assert patched.status_code == 200
    assert patched.json()["language_preference"] == "hi"

    detail = client.get(f"/api/chat/conversations/{cid}", headers=hdr_a).json()
    assert detail["language_preference"] == "hi"
    assert detail["messages"][0]["content"].startswith("నాకు")

    # User B cannot update User A's conversation language
    assert (
        client.patch(
            f"/api/chat/conversations/{cid}/language",
            headers=hdr_b,
            json={"language_preference": "en"},
        ).status_code
        == 404
    )
