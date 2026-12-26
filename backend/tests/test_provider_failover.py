"""Tests for primary -> secondary LLM provider failover, multilingual context, and duplicate-order prevention."""

from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace
from typing import Any

import groq
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.main import app
from app.schemas.chat import ChatMessageInput
from app.services.ai_agent_service import run_ai_genie_chat
from app.services.auth_service import get_user_by_id
from app.services.llm_provider_service import LLMProviderSpec, build_provider_chain
from app.utils.exceptions import AppError
from app.utils.security import decode_access_token
from tests.conftest import get_eval_token, make_auth_header


class _ScriptedClient:
    def __init__(self, script: list[Any]) -> None:
        self._script = script
        self.calls: list[dict[str, Any]] = []
        self.chat = SimpleNamespace(completions=self)

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        item = self._script[min(len(self.calls) - 1, len(self._script) - 1)]
        if isinstance(item, BaseException):
            raise item
        return item


def _tool_resp(call_id: str, name: str, args: dict[str, Any]) -> Any:
    tc = SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tc]))]
    )


def _text_resp(text: str) -> Any:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text, tool_calls=[]))]
    )


def _asgi_factory(headers=None, timeout=None, auth=None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        headers=headers,
        timeout=timeout or httpx.Timeout(30.0),
        auth=auth,
    )


def test_provider_chain_ordering_and_placeholder_filtering() -> None:
    cfg = Settings(
        GROQ_API_KEY="gsk_real_primary_key_123456",
        GROQ_MODEL="openai/gpt-oss-120b",
        GROQ_FALLBACK_MODEL="openai/gpt-oss-20b",
        FALLBACK_PROVIDER="gemini",
        FALLBACK_API_KEY="AIza_real_secondary_key",
        FALLBACK_BASE_URL="https://generativelanguage.googleapis.com/v1beta/openai/",
        FALLBACK_MODEL="gemini-3.5-flash-lite",
    )
    chain = build_provider_chain(cfg)
    assert [(p.name, p.model) for p in chain] == [
        ("groq", "openai/gpt-oss-120b"),
        ("gemini", "gemini-3.5-flash-lite"),
        ("groq-backup", "openai/gpt-oss-20b"),
    ]

    # Placeholder fallback key must be ignored
    cfg_no_fb = Settings(
        GROQ_API_KEY="gsk_real_primary_key_123456",
        GROQ_MODEL="openai/gpt-oss-120b",
        GROQ_FALLBACK_MODEL="",
        FALLBACK_API_KEY="your_gemini_api_key_here",
        FALLBACK_MODEL="gemini-2.5-flash",
    )
    assert [(p.name, p.model) for p in build_provider_chain(cfg_no_fb)] == [
        ("groq", "openai/gpt-oss-120b")
    ]


def test_instant_failover_on_429_preserves_telugu_and_mcp_tools(
    client: TestClient, seeded_db: Session
) -> None:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    rl_err = groq.RateLimitError(
        "Rate limit exceeded",
        response=httpx.Response(429, request=req, headers={"retry-after": "15"}),
        body=None,
    )

    primary = _ScriptedClient([rl_err])
    secondary = _ScriptedClient(
        [
            _tool_resp("tc_1", "search_restaurants", {"city": "Bengaluru", "budget": 400}),
            _text_resp("మీ ₹400 బడ్జెట్‌లో అందుబాటులో ఉన్న రెస్టారెంట్: Test Spice House (R001)."),
        ]
    )

    providers = [
        LLMProviderSpec(name="groq", model="openai/gpt-oss-120b", client_type="groq", api_key="k1", is_primary=True, client_override=primary),
        LLMProviderSpec(name="gemini", model="gemini-2.5-flash", client_type="openai", api_key="k2", client_override=secondary),
    ]

    token = get_eval_token(client, diet="veg", city="Bengaluru", budget=400)
    uid = int(decode_access_token(token)["sub"])
    user = get_user_by_id(seeded_db, uid)

    t0 = time.monotonic()
    res = asyncio.run(
        run_ai_genie_chat(
            user=user,
            bearer_token=token,
            message="నాకు 400 రూపాయల లోపు వెజిటేరియన్ రెస్టారెంట్లు చూపించు.",
            history=[ChatMessageInput(role="user", content="నమస్కారం")],
            language_preference="te",
            providers_override=providers,
            mcp_url="http://testserver/mcp",
            httpx_client_factory=_asgi_factory,
        )
    )
    elapsed = time.monotonic() - t0

    # Zero 15-second wait! Switched instantaneously to secondary provider
    assert elapsed < 5.0
    assert res.provider_used == "gemini"
    assert res.fallback_used is True
    assert res.model == "gemini-2.5-flash"
    assert res.detected_language == "te"
    assert res.language_preference == "te"
    assert "Test Spice House (R001)" in res.reply
    assert [t.tool_name for t in res.tool_calls] == ["search_restaurants"]
    assert not res.tool_calls[0].is_error

    # Secondary received the EXACT same Telugu system prompt & conversation history!
    sys_msg = secondary.calls[0]["messages"][0]["content"]
    assert "Telugu" in sys_msg
    assert any(m.get("content") == "నమస్కారం" for m in secondary.calls[0]["messages"])


def test_midturn_5xx_failover_prevents_duplicate_order_placement(
    client: TestClient, seeded_db: Session
) -> None:
    token = get_eval_token(client, diet="veg", city="Bengaluru", budget=500)
    hdr = make_auth_header(token)
    uid = int(decode_access_token(token)["sub"])
    user = get_user_by_id(seeded_db, uid)

    # Pre-add D0001 and generate a valid confirmation_id via real API
    assert client.post("/api/cart/items", headers=hdr, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    cfm_id = client.post("/api/orders/preview", headers=hdr).json()["confirmation_id"]

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    err_503 = groq.InternalServerError("server error", response=httpx.Response(503, request=req), body=None)

    # Primary places the order cleanly on step 1, then crashes with 503 on step 2!
    primary = _ScriptedClient(
        [
            _tool_resp("tc_1", "place_order", {"confirmation_id": cfm_id}),
            err_503,
        ]
    )
    # Fallback takes over on step 2 and mistakenly tries to call place_order AGAIN with the same cfm_id!
    secondary = _ScriptedClient(
        [
            _tool_resp("tc_2", "place_order", {"confirmation_id": cfm_id}),
            _text_resp("Your order has been placed successfully!"),
        ]
    )

    providers = [
        LLMProviderSpec(name="groq", model="openai/gpt-oss-120b", client_type="groq", api_key="k1", is_primary=True, client_override=primary),
        LLMProviderSpec(name="openai", model="gpt-4o-mini", client_type="openai", api_key="k2", client_override=secondary),
    ]

    res = asyncio.run(
        run_ai_genie_chat(
            user=user,
            bearer_token=token,
            message=f"Yes, confirm and place order {cfm_id}",
            history=[],
            providers_override=providers,
            mcp_url="http://testserver/mcp",
            httpx_client_factory=_asgi_factory,
        )
    )

    assert res.fallback_used is True
    assert res.provider_used == "openai"
    assert res.order_updated is True
    assert "placed successfully" in res.reply

    # CRITICAL: Only ONE order exists in SQLite (no duplicate order!)
    orders = client.get("/api/orders", headers=hdr).json()
    assert len(orders) == 1
    assert orders[0]["status"] == "PLACED"
    # Second duplicate place_order was served from idempotency cache (is_error=False, no DB error)
    assert all(not tc.is_error for tc in res.tool_calls)


def test_all_providers_exhausted_hides_technical_details(
    client: TestClient, seeded_db: Session
) -> None:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    rl_err = groq.RateLimitError(
        "Groq TPM limit 8000 exceeded on org_secret",
        response=httpx.Response(429, request=req, headers={"retry-after": "12"}),
        body=None,
    )
    providers = [
        LLMProviderSpec(name="groq", model="openai/gpt-oss-120b", client_type="groq", api_key="k1", is_primary=True, client_override=_ScriptedClient([rl_err])),
        LLMProviderSpec(name="gemini", model="gemini-2.5-flash", client_type="openai", api_key="k2", client_override=_ScriptedClient([rl_err])),
    ]
    token = get_eval_token(client, diet="veg", city="Bengaluru", budget=400)
    uid = int(decode_access_token(token)["sub"])
    user = get_user_by_id(seeded_db, uid)

    with pytest.raises(AppError) as exc_info:
        asyncio.run(
            run_ai_genie_chat(
                user=user,
                bearer_token=token,
                message="hi",
                history=[],
                providers_override=providers,
                mcp_url="http://testserver/mcp",
                httpx_client_factory=_asgi_factory,
            )
        )

    err = exc_info.value
    assert err.status_code == 429
    # Must NOT leak provider names, TPM limits, org IDs, or API errors to customer
    lower_msg = err.message.lower()
    assert "groq" not in lower_msg
    assert "tpm" not in lower_msg
    assert "gemini" not in lower_msg
    assert "org_secret" not in lower_msg
    assert err.details["retry_after_seconds"] == 12


def test_chat_status_reports_fallback_without_keys(client: TestClient) -> None:
    resp = client.get("/api/chat/status")
    assert resp.status_code == 200
    body = resp.json()
    assert "fallback_configured" in body
    assert "api_key" not in str(body).lower()


def test_gemini_preserves_thought_signature_and_handles_cross_provider_calls(
    client: TestClient, seeded_db: Session
) -> None:
    """Verify Gemini 3.x thought_signature is preserved on follow-up tool turns
    and missing signatures from Groq are populated with skip_thought_signature_validator.
    """
    from app.services.llm_provider_service import _prepare_messages_for_provider

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    timeout_err = groq.APITimeoutError(request=req)

    # Simulate Gemini returning a tool call carrying extra_content.google.thought_signature
    sig_payload = {"google": {"thought_signature": "real-gemini-sig-xyz"}}
    tc_with_sig = SimpleNamespace(
        id="tc_gem_1",
        type="function",
        function=SimpleNamespace(
            name="search_restaurants",
            arguments=json.dumps({"city": "Bengaluru", "budget": 400}),
        ),
        extra_content=sig_payload,
    )
    gem_step1 = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tc_with_sig]))]
    )

    primary = _ScriptedClient([timeout_err])
    secondary = _ScriptedClient(
        [
            gem_step1,
            _text_resp("Found Test Spice House (R001) in Bengaluru!"),
        ]
    )

    providers = [
        LLMProviderSpec(name="groq", model="openai/gpt-oss-120b", client_type="groq", api_key="k1", is_primary=True, client_override=primary),
        LLMProviderSpec(
            name="gemini",
            model="gemini-3.5-flash-lite",
            client_type="openai",
            api_key="k2",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            client_override=secondary,
        ),
    ]

    token = get_eval_token(client, diet="veg", city="Bengaluru", budget=400)
    uid = int(decode_access_token(token)["sub"])
    user = get_user_by_id(seeded_db, uid)

    res = asyncio.run(
        run_ai_genie_chat(
            user=user,
            bearer_token=token,
            message="Find restaurants in Bengaluru under 400",
            history=[],
            providers_override=providers,
            mcp_url="http://testserver/mcp",
            httpx_client_factory=_asgi_factory,
        )
    )

    assert res.provider_used == "gemini"
    assert res.fallback_used is True
    assert "Test Spice House" in res.reply

    # Step 2 request sent to Gemini MUST preserve the exact thought_signature!
    step2_msgs = secondary.calls[1]["messages"]
    assistant_tool_msg = next(m for m in step2_msgs if m.get("role") == "assistant" and m.get("tool_calls"))
    assert assistant_tool_msg["tool_calls"][0]["extra_content"] == sig_payload

    # Cross-provider check: Groq tool call (no extra_content) -> Gemini adds skip validator
    groq_origin_msgs = [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {"id": "g1", "type": "function", "function": {"name": "view_cart", "arguments": "{}"}}
            ],
        }
    ]
    gem_prepared = _prepare_messages_for_provider(providers[1], groq_origin_msgs)
    assert (
        gem_prepared[0]["tool_calls"][0]["extra_content"]["google"]["thought_signature"]
        == "skip_thought_signature_validator"
    )
    # Original list must NOT be mutated
    assert "extra_content" not in groq_origin_msgs[0]["tool_calls"][0]

    # Reverse direction: Gemini tool call -> Groq strips extra_content cleanly
    groq_prepared = _prepare_messages_for_provider(providers[0], [assistant_tool_msg])
    assert "extra_content" not in groq_prepared[0]["tool_calls"][0]


def test_groq_connection_error_and_gemini_failure_return_safe_error(
    client: TestClient, seeded_db: Session
) -> None:
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    conn_err = groq.APIConnectionError(request=req)
    fb_req = httpx.Request("POST", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
    fb_err = groq.NotFoundError(
        "Model not found on secret_gemini_key_123",
        response=httpx.Response(404, request=fb_req),
        body=None,
    )

    providers = [
        LLMProviderSpec(name="groq", model="openai/gpt-oss-120b", client_type="groq", api_key="k1", is_primary=True, client_override=_ScriptedClient([conn_err])),
        LLMProviderSpec(
            name="gemini",
            model="gemini-3.5-flash-lite",
            client_type="openai",
            api_key="k2",
            base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
            client_override=_ScriptedClient([fb_err]),
        ),
    ]
    token = get_eval_token(client, diet="veg", city="Bengaluru", budget=400)
    uid = int(decode_access_token(token)["sub"])
    user = get_user_by_id(seeded_db, uid)

    with pytest.raises(AppError) as exc_info:
        asyncio.run(
            run_ai_genie_chat(
                user=user,
                bearer_token=token,
                message="Find food",
                history=[],
                providers_override=providers,
                mcp_url="http://testserver/mcp",
                httpx_client_factory=_asgi_factory,
            )
        )

    err = exc_info.value
    assert err.status_code == 502
    assert err.code == "AI_MODEL_NOT_FOUND"
    assert "secret_gemini_key" not in err.message.lower()
    assert "gemini" not in err.message.lower()
    assert "groq" not in err.message.lower()
