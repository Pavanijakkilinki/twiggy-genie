"""Tests for persistent SQLite chat conversations, history restoration, and user isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.schemas.chat import ChatResponse, ToolTraceItem
from app.services.chat_history_service import redact_sensitive_text
from app.utils.exceptions import AppError
from tests.conftest import get_eval_token, make_auth_header


def test_secret_redaction_strips_api_keys_and_bearer_tokens() -> None:
    fake_api_key = "gsk_" + "x" * 24
    fake_jwt = "eyJ" + "a" * 16 + ".abc.def"
    raw = f"Oops my key is {fake_api_key} and Authorization: Bearer {fake_jwt}"
    cleaned = redact_sensitive_text(raw)
    assert fake_api_key not in cleaned
    assert fake_jwt not in cleaned
    assert "[REDACTED_API_KEY]" in cleaned
    assert "Bearer [REDACTED]" in cleaned


def test_persistent_conversations_multiturn_switching_and_no_duplicates(
    client: TestClient, monkeypatch
) -> None:
    seen_histories: list[list[str]] = []

    async def _fake_chat(**kwargs):
        msg = kwargs["message"]
        hist = kwargs["history"]
        seen_histories.append([h.content for h in hist])
        return ChatResponse(
            reply=f"Echo: {msg}",
            model="openai/gpt-oss-120b",
            tool_calls=[
                ToolTraceItem(
                    tool_name="search_restaurants",
                    arguments={"city": "Bengaluru", "token": "super-secret"},
                    is_error=False,
                    result_summary="Found 1 matching restaurant",
                )
            ],
            mcp_tools_available=["search_restaurants"],
            cart_updated="add" in msg.lower(),
            order_updated="place" in msg.lower(),
        )

    monkeypatch.setattr("app.routes.chat.run_ai_genie_chat", _fake_chat)

    token_a = get_eval_token(client, diet="veg", city="Bengaluru", budget=400)
    token_b = get_eval_token(client, diet="jain", city="Mumbai", budget=500)
    hdr_a = make_auth_header(token_a)
    hdr_b = make_auth_header(token_b)

    # 1. Start Conversation 1 implicitly on first message
    r1 = client.post(
        "/api/chat",
        headers=hdr_a,
        json={"message": "Find open veg restaurants in Bengaluru", "history": []},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    conv1_id = d1["conversation_id"]
    assert conv1_id and conv1_id.startswith("CONV-")
    assert d1["conversation_title"] == "Find open veg restaurants in Bengaluru"

    # 2. Continue Conversation 1 even with EMPTY client history (backend loads from SQLite!)
    r2 = client.post(
        "/api/chat",
        headers=hdr_a,
        json={
            "message": "Add D0001 to my cart",
            "history": [],
            "conversation_id": conv1_id,
        },
    )
    assert r2.status_code == 200
    # Backend fed Turn 1 user + assistant from DB into LLM!
    assert len(seen_histories[1]) == 2
    assert seen_histories[1][0] == "Find open veg restaurants in Bengaluru"

    # 3. Real cart add + preview + order placement do NOT erase chat history
    client.post("/api/cart/items", headers=hdr_a, json={"dish_id": "D0001", "quantity": 1})
    cfm = client.post("/api/orders/preview", headers=hdr_a).json()["confirmation_id"]
    assert client.post("/api/orders", headers=hdr_a, json={"confirmation_id": cfm}).status_code == 201

    detail1 = client.get(f"/api/chat/conversations/{conv1_id}", headers=hdr_a)
    assert detail1.status_code == 200
    msgs1 = detail1.json()["messages"]
    assert [m["role"] for m in msgs1] == ["user", "assistant", "user", "assistant"]
    # Secrets redacted inside stored tool trace arguments!
    assert msgs1[1]["tool_calls"][0]["arguments"]["token"] == "[REDACTED]"

    # 4. Start a New Chat (Conversation 2) without deleting Conversation 1
    new_conv = client.post("/api/chat/conversations", headers=hdr_a, json={})
    assert new_conv.status_code == 201
    conv2_id = new_conv.json()["id"]
    assert conv2_id != conv1_id

    r3 = client.post(
        "/api/chat",
        headers=hdr_a,
        json={"message": "What is Jain food?", "history": [], "conversation_id": conv2_id},
    )
    assert r3.status_code == 200
    assert r3.json()["conversation_title"] == "What is Jain food?"

    # User A lists both conversations (newest updated first)
    list_a = client.get("/api/chat/conversations", headers=hdr_a).json()
    assert [c["id"] for c in list_a] == [conv2_id, conv1_id]
    assert list_a[1]["message_count"] == 4

    # 5. User B cannot see, view, continue, or delete User A's conversations
    assert client.get("/api/chat/conversations", headers=hdr_b).json() == []
    assert client.get(f"/api/chat/conversations/{conv1_id}", headers=hdr_b).status_code == 404
    assert client.delete(f"/api/chat/conversations/{conv1_id}", headers=hdr_b).status_code == 404
    assert (
        client.post(
            "/api/chat",
            headers=hdr_b,
            json={"message": "Hijack", "conversation_id": conv1_id},
        ).status_code
        == 404
    )

    # 6. Deleting Conversation 2 preserves Conversation 1
    del_resp = client.delete(f"/api/chat/conversations/{conv2_id}", headers=hdr_a)
    assert del_resp.status_code == 200
    list_after = client.get("/api/chat/conversations", headers=hdr_a).json()
    assert [c["id"] for c in list_after] == [conv1_id]


def test_rate_limit_error_does_not_persist_orphan_message(
    client: TestClient, monkeypatch
) -> None:
    async def _fail_429(**_kwargs):
        raise AppError(
            message="Please wait 8 seconds.",
            status_code=429,
            code="AI_RATE_LIMITED",
            details={"retry_after_seconds": 8},
        )

    monkeypatch.setattr("app.routes.chat.run_ai_genie_chat", _fail_429)
    token = get_eval_token(client, diet="veg")
    hdr = make_auth_header(token)

    conv_id = client.post("/api/chat/conversations", headers=hdr, json={}).json()["id"]
    resp = client.post(
        "/api/chat",
        headers=hdr,
        json={"message": "Will fail with 429", "conversation_id": conv_id},
    )
    assert resp.status_code == 429

    # Zero messages persisted on failed turn (no duplicates when user retries!)
    detail = client.get(f"/api/chat/conversations/{conv_id}", headers=hdr).json()
    assert detail["messages"] == []
