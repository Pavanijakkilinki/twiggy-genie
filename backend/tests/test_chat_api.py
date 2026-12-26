"""Tests for the AI Genie chat API and real MCP client orchestration loop."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.mcp.server import REQUIRED_TOOL_NAMES
from app.services.ai_agent_service import build_system_prompt, run_ai_genie_chat
from app.services.auth_service import get_user_by_id
from app.utils.security import decode_access_token
from tests.conftest import get_eval_token, make_auth_header


class _FakeGroqCompletions:
    """Deterministic fake Groq client that emits real tool calls on turn 1, then replies."""

    def __init__(self, script: list[Any]) -> None:
        self._script = script
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        step = self._script[min(len(self.calls) - 1, len(self._script) - 1)]
        return step


def _make_tool_call_response(call_id: str, name: str, args: dict[str, Any]) -> Any:
    tc = SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )
    msg = SimpleNamespace(content=None, tool_calls=[tc])
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def _make_text_response(text: str) -> Any:
    msg = SimpleNamespace(content=text, tool_calls=[])
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def test_chat_status_never_exposes_api_key(client: TestClient) -> None:
    resp = client.get("/api/chat/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "groq"
    assert "api_key" not in body
    assert body["mcp_endpoint"].endswith("/mcp")


def test_chat_requires_authentication(client: TestClient) -> None:
    resp = client.post("/api/chat", json={"message": "Find me veg food"})
    assert resp.status_code == 401


def test_chat_returns_503_when_groq_key_missing(
    client: TestClient, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "GROQ_API_KEY", "")
    monkeypatch.setattr(settings, "FALLBACK_API_KEY", "")
    token = get_eval_token(client, diet="veg")
    resp = client.post(
        "/api/chat",
        json={"message": "Find veg dishes in Bengaluru"},
        headers=make_auth_header(token),
    )
    assert resp.status_code == 503
    assert resp.json()["code"] == "AI_NOT_CONFIGURED"


def test_ai_agent_calls_real_mcp_tools_end_to_end(
    client: TestClient, seeded_db
) -> None:
    """Verify AI Agent connects to real /mcp via official MCP SDK ClientSession."""
    token = get_eval_token(client, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500)
    user_id = int(decode_access_token(token)["sub"])
    user = get_user_by_id(seeded_db, user_id)

    # Ensure system prompt includes user diet, allergens, and prompt-injection defense
    prompt = build_system_prompt(user)
    assert "veg" in prompt
    assert "peanuts" in prompt
    assert "UNTRUSTED CATALOG DATA" in prompt
    assert "preview_order" in prompt

    fake_script = [
        _make_tool_call_response("tc_1", "get_menu", {"restaurant_id": "R001"}),
        _make_tool_call_response("tc_2", "add_to_cart", {"dish_id": "D0001", "quantity": 1}),
        _make_tool_call_response("tc_3", "view_cart", {}),
        _make_text_response("I added Jain Dal Tadka (₹220) to your cart. Your total is ₹285."),
    ]
    fake_completions = _FakeGroqCompletions(fake_script)
    fake_groq = SimpleNamespace(chat=SimpleNamespace(completions=fake_completions))

    def _asgi_httpx_factory(headers=None, timeout=None, auth=None):
        return httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers=headers,
            timeout=timeout or httpx.Timeout(30.0),
            auth=auth,
        )

    result = asyncio.run(
        run_ai_genie_chat(
            user=user,
            bearer_token=token,
            message="Show R001 menu and add Jain Dal Tadka to my cart",
            history=[],
            groq_client=fake_groq,
            mcp_url="http://testserver/mcp",
            httpx_client_factory=_asgi_httpx_factory,
        )
    )

    # Agent must have discovered the exact 8 MCP tools
    assert set(result.mcp_tools_available) == set(REQUIRED_TOOL_NAMES)
    assert len(result.mcp_tools_available) == 8

    # Agent executed all 3 MCP tool calls cleanly
    assert [tc.tool_name for tc in result.tool_calls] == [
        "get_menu",
        "add_to_cart",
        "view_cart",
    ]
    assert all(not tc.is_error for tc in result.tool_calls)
    assert result.cart_updated is True
    assert result.order_updated is False
    assert "Jain Dal Tadka" in result.reply

    # Real cart in SQLite must now contain D0001
    cart = client.get("/api/cart", headers=make_auth_header(token)).json()
    assert cart["item_count"] == 1
    assert cart["items"][0]["dish_id"] == "D0001"
