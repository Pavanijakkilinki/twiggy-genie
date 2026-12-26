"""Comprehensive tests for AI Genie workflows, multi-turn context, and TaskGroup error recovery."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import groq
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.main import app
from app.models.dish import Dish
from app.services.ai_agent_service import (
    _classify_groq_error,
    _classify_mcp_error,
    run_ai_genie_chat,
    unwrap_exceptions,
)
from app.services.auth_service import get_user_by_id
from app.schemas.chat import ChatMessageInput
from app.utils.exceptions import AppError
from app.utils.security import decode_access_token
from tests.conftest import get_eval_token, make_auth_header


class _ScriptedCompletions:
    def __init__(self, script: list[Any]) -> None:
        self._script = script
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        action = self._script[min(len(self.calls) - 1, len(self._script) - 1)]
        if isinstance(action, BaseException):
            raise action
        return action


def _tool_resp(call_id: str, name: str, raw_args: str | dict[str, Any]) -> Any:
    args_str = raw_args if isinstance(raw_args, str) else json.dumps(raw_args)
    tc = SimpleNamespace(
        id=call_id,
        type="function",
        function=SimpleNamespace(name=name, arguments=args_str),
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


def _run_chat(
    *,
    client: TestClient,
    db: Session,
    token: str,
    message: str,
    script: list[Any],
    history: list[ChatMessageInput] | None = None,
):
    uid = int(decode_access_token(token)["sub"])
    user = get_user_by_id(db, uid)
    completions = _ScriptedCompletions(script)
    fake_groq = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    res = asyncio.run(
        run_ai_genie_chat(
            user=user,
            bearer_token=token,
            message=message,
            history=history or [],
            groq_client=fake_groq,
            mcp_url="http://testserver/mcp",
            httpx_client_factory=_asgi_factory,
        )
    )
    return res, completions


def test_exception_group_unwrapping_and_classification() -> None:
    inner = httpx.ConnectError("Connection refused")
    nested = BaseExceptionGroup(
        "unhandled errors in a TaskGroup",
        [BaseExceptionGroup("inner group", [inner])],
    )
    leaves = unwrap_exceptions(nested)
    assert leaves == [inner]

    mcp_err = _classify_mcp_error(nested, "http://127.0.0.1:8000/mcp")
    assert mcp_err.status_code == 503
    assert mcp_err.code == "MCP_UNREACHABLE"
    assert "TaskGroup" not in mcp_err.message

    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    res_401 = httpx.Response(401, request=req)
    res_404 = httpx.Response(404, request=req)
    res_429 = httpx.Response(429, request=req)
    assert _classify_groq_error(groq.AuthenticationError("bad", response=res_401, body=None)).code == "AI_AUTH_ERROR"
    assert _classify_groq_error(groq.NotFoundError("missing", response=res_404, body=None)).code == "AI_MODEL_NOT_FOUND"
    assert _classify_groq_error(groq.RateLimitError("slow", response=res_429, body=None)).code == "AI_RATE_LIMITED"
    assert _classify_groq_error(groq.APITimeoutError(request=req)).code == "AI_TIMEOUT"


def test_greeting_and_general_food_question_skip_mcp_tools(
    client: TestClient, seeded_db: Session
) -> None:
    token = get_eval_token(client, diet="veg", city="Bengaluru", budget=400)

    greet, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Hi there!",
        script=[_text_resp("Hello! I am Twiggy Genie. How can I help you order food today?")],
    )
    assert greet.tool_calls == []
    assert len(greet.mcp_tools_available) == 8

    food_q, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="What is the difference between veg and Jain food?",
        script=[_text_resp("Jain food is vegetarian and also excludes root vegetables like onion and garlic.")],
    )
    assert food_q.tool_calls == []
    assert "Jain" in food_q.reply


def test_dish_recommendations_under_150_and_search_under_400(
    client: TestClient, seeded_db: Session
) -> None:
    # Add one affordable ₹120 veg dish to R001 in ephemeral test DB
    seeded_db.add(
        Dish(
            id="D0150",
            restaurant_id="R001",
            name="Budget Poha Bowl",
            veg_type="veg",
            jain_friendly=True,
            spice_level="mild",
            allergens=[],
            price=120.0,
            prep_minutes=10,
            rating=4.4,
            is_available=True,
        )
    )
    seeded_db.commit()

    token = get_eval_token(client, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=400)

    # Search under ₹400
    r400, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Find open veg restaurants in Bengaluru under ₹400",
        script=[
            _tool_resp("tc1", "search_restaurants", {"city": "Bengaluru", "budget": 400, "only_open": True}),
            _text_resp("Found Test Spice House (R001) with safe veg options under ₹400."),
        ],
    )
    assert [t.tool_name for t in r400.tool_calls] == ["search_restaurants"]
    assert not r400.tool_calls[0].is_error

    # Dish recommendation under ₹150 (search_restaurants -> get_menu)
    r150, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Suggest veg dishes under ₹150",
        script=[
            _tool_resp("tc1", "search_restaurants", {"city": "Bengaluru", "budget": 150, "only_open": True}),
            _tool_resp("tc2", "get_menu", {"restaurant_id": "R001"}),
            _text_resp("Try Budget Poha Bowl (D0150) for ₹120 at Test Spice House (R001)."),
        ],
    )
    assert [t.tool_name for t in r150.tool_calls] == ["search_restaurants", "get_menu"]
    assert all(not t.is_error for t in r150.tool_calls)
    assert "D0150" in r150.reply


def test_multiturn_context_allergen_block_and_order_confirmation(
    client: TestClient, seeded_db: Session
) -> None:
    token = get_eval_token(client, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500)
    hdr = make_auth_header(token)

    # Turn 1: Add D0001
    t1, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Add 1 Jain Dal Tadka (D0001) to my cart",
        script=[
            _tool_resp("tc1", "add_to_cart", {"dish_id": "D0001", "quantity": 1}),
            _text_resp("Added 1x Jain Dal Tadka (D0001) for ₹220."),
        ],
    )
    assert t1.cart_updated is True

    # Turn 2: Follow-up "add two more" carries history to Groq
    history = [
        ChatMessageInput(role="user", content="Add 1 Jain Dal Tadka (D0001) to my cart"),
        ChatMessageInput(role="assistant", content=t1.reply),
    ]
    t2, comps2 = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Add two more",
        history=history,
        script=[
            _tool_resp("tc2", "add_to_cart", {"dish_id": "D0001", "quantity": 2}),
            _text_resp("Updated! You now have 3x Jain Dal Tadka (₹660 subtotal)."),
        ],
    )
    assert any(m["content"] == "Add two more" for m in comps2.calls[0]["messages"])
    assert any("D0001" in (m.get("content") or "") for m in comps2.calls[0]["messages"])
    assert client.get("/api/cart", headers=hdr).json()["item_count"] == 3

    # Turn 3: Allergen dish D0003 rejected by MCP; agent recovers cleanly
    t3, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Add Peanut Chutney Dosa (D0003)",
        script=[
            _tool_resp("tc3", "add_to_cart", {"dish_id": "D0003", "quantity": 1}),
            _text_resp("Sorry, Peanut Chutney Dosa contains peanuts which is blocked by your allergy profile."),
        ],
    )
    assert t3.tool_calls[0].is_error is True
    assert "peanuts" in t3.tool_calls[0].result_summary.lower()

    # Turn 4: Preview order
    t4, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Preview my order",
        script=[
            _tool_resp("tc4", "preview_order", {}),
            _text_resp("Preview ready! Please confirm to place your order."),
        ],
    )
    assert t4.tool_calls[0].tool_name == "preview_order"
    assert not t4.tool_calls[0].is_error
    # Extract confirmation ID directly from trace summary
    summary = t4.tool_calls[0].result_summary
    cfm_id = summary.split("(")[1].split(")")[0]
    assert cfm_id.startswith("CFM-")

    # Turn 5: Place order with real confirmation_id
    t5, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message=f"Yes, confirm and place order {cfm_id}",
        script=[
            _tool_resp("tc5", "place_order", {"confirmation_id": cfm_id}),
            _text_resp("Your order has been placed!"),
        ],
    )
    assert t5.order_updated is True
    assert not t5.tool_calls[0].is_error
    assert len(client.get("/api/orders", headers=hdr).json()) == 1


def test_invalid_args_unknown_tool_and_tool_use_failed_recovery(
    client: TestClient, seeded_db: Session
) -> None:
    token = get_eval_token(client, diet="veg", city="Bengaluru", budget=400)

    # Invalid JSON args + unknown tool name both recover gracefully inside the loop
    res, _ = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Test broken tool calls",
        script=[
            _tool_resp("tc1", "add_to_cart", "{bad json"),
            _tool_resp("tc2", "nonexistent_tool", {}),
            _text_resp("Recovered cleanly and explained what went wrong."),
        ],
    )
    assert [t.is_error for t in res.tool_calls] == [True, True]
    assert "Recovered cleanly" in res.reply

    # Groq BadRequestError with tool_use_failed retries once and succeeds
    req = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    res_400 = httpx.Response(400, request=req)
    retry_res, retry_comps = _run_chat(
        client=client,
        db=seeded_db,
        token=token,
        message="Show me open restaurants",
        script=[
            groq.BadRequestError("tool_use_failed", response=res_400, body=None),
            _text_resp("Recovered after retrying tool formatting!"),
        ],
    )
    assert len(retry_comps.calls) == 2
    assert "Recovered" in retry_res.reply

    # Hard Groq auth error raises structured AppError (no TaskGroup wrapper)
    res_401 = httpx.Response(401, request=req)
    with pytest.raises(AppError) as exc_info:
        _run_chat(
            client=client,
            db=seeded_db,
            token=token,
            message="hi",
            script=[groq.AuthenticationError("invalid key", response=res_401, body=None)],
        )
    assert exc_info.value.code == "AI_AUTH_ERROR"
