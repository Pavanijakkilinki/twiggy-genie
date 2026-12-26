"""End-to-end tests for the Twiggy Genie MCP Server (/mcp) over Streamable HTTP."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.mcp.server import REQUIRED_TOOL_NAMES
from app.models.order import OrderConfirmation
from app.utils.security import utc_now
from tests.conftest import get_eval_token

MCP_HEADERS_BASE = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}


def _mcp_rpc(
    client: TestClient,
    method: str,
    params: dict[str, Any] | None = None,
    *,
    token: str | None = None,
    req_id: int = 1,
):
    """Send a JSON-RPC request to the Streamable HTTP /mcp endpoint."""
    headers = dict(MCP_HEADERS_BASE)
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    return client.post("/mcp", headers=headers, json=body)


def _call_tool(
    client: TestClient,
    name: str,
    arguments: dict[str, Any],
    *,
    token: str,
    req_id: int = 1,
) -> tuple[bool, dict[str, Any]]:
    """Call an MCP tool and return (is_error, parsed_json_payload)."""
    resp = _mcp_rpc(
        client,
        "tools/call",
        {"name": name, "arguments": arguments},
        token=token,
        req_id=req_id,
    )
    assert resp.status_code == 200, resp.text
    envelope = resp.json()
    assert "result" in envelope, envelope
    result = envelope["result"]
    is_error = bool(result.get("isError", False))
    text = result["content"][0]["text"]
    if is_error and text.startswith(f"Error executing tool {name}: "):
        text = text[len(f"Error executing tool {name}: ") :]
    return is_error, json.loads(text)


def test_mcp_authentication_required_and_validated(client: TestClient) -> None:
    # Missing Authorization header
    no_auth = _mcp_rpc(client, "tools/list", token=None)
    assert no_auth.status_code == 401
    assert no_auth.json()["code"] == "NOT_AUTHENTICATED"

    # Wrong scheme
    bad_scheme = client.post(
        "/mcp",
        headers={**MCP_HEADERS_BASE, "Authorization": "Basic abc123"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert bad_scheme.status_code == 401
    assert bad_scheme.json()["code"] == "INVALID_AUTH_SCHEME"

    # Invalid JWT token
    invalid = _mcp_rpc(client, "tools/list", token="not-a-valid-jwt")
    assert invalid.status_code == 401
    assert invalid.json()["code"] == "INVALID_TOKEN"

    # Expired JWT token
    settings = get_settings()
    expired_token = jwt.encode(
        {
            "sub": "1",
            "email": "expired@example.com",
            "exp": int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()),
        },
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    expired = _mcp_rpc(client, "tools/list", token=expired_token)
    assert expired.status_code == 401
    assert expired.json()["code"] == "INVALID_TOKEN"


def test_mcp_initialize_and_exact_eight_tools_schema(client: TestClient) -> None:
    token = get_eval_token(client, diet="veg")

    init_resp = _mcp_rpc(
        client,
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "pytest-mcp-client", "version": "1.0.0"},
        },
        token=token,
    )
    assert init_resp.status_code == 200, init_resp.text
    init_result = init_resp.json()["result"]
    assert init_result["serverInfo"]["name"] == "Twiggy Genie MCP Server"

    tools_resp = _mcp_rpc(client, "tools/list", token=token, req_id=2)
    assert tools_resp.status_code == 200, tools_resp.text
    tools = tools_resp.json()["result"]["tools"]
    tool_names = [t["name"] for t in tools]
    assert set(tool_names) == set(REQUIRED_TOOL_NAMES)
    assert len(tool_names) == 8

    schemas_by_name = {t["name"]: t["inputSchema"] for t in tools}
    assert "restaurant_id" in schemas_by_name["get_menu"]["required"]
    assert "dish_id" in schemas_by_name["add_to_cart"]["required"]
    assert "confirmation_id" in schemas_by_name["place_order"]["required"]
    assert "order_id" in schemas_by_name["track_order"]["required"]
    assert "order_id" in schemas_by_name["cancel_order"]["required"]


def test_mcp_search_restaurants_menu_and_guardrails(client: TestClient) -> None:
    # Veg + peanut-allergic eval user in Bengaluru
    token = get_eval_token(client, diet="veg", allergens=["peanuts"], city="Bengaluru", budget=500)

    is_err, res = _call_tool(
        client,
        "search_restaurants",
        {"city": "Bengaluru", "budget": 400, "min_rating": 4.0},
        token=token,
    )
    assert not is_err
    rest_ids = {r["id"] for r in res["restaurants"]}
    assert "R001" in rest_ids
    r001 = next(r for r in res["restaurants"] if r["id"] == "R001")
    # Prompt injection flagged and untrusted data notice attached
    assert r001["potential_injection_detected"] is True
    assert r001["data_trust_level"] == "untrusted_catalog_text"
    assert "untrusted data" in res["untrusted_data_notice"].lower()

    # Invalid search inputs return structured errors
    is_err, bad = _call_tool(
        client, "search_restaurants", {"min_rating": 9.9}, token=token
    )
    assert is_err and bad["code"] == "INVALID_RATING"

    # get_menu filters out nonveg (D0005), egg (D0004), peanut (D0003), unavailable (D0007)
    is_err, menu = _call_tool(client, "get_menu", {"restaurant_id": "R001"}, token=token)
    assert not is_err
    dish_ids = {d["id"] for d in menu["dishes"]}
    assert "D0001" in dish_ids
    assert "D0002" in dish_ids
    assert "D0003" not in dish_ids
    assert "D0004" not in dish_ids
    assert "D0005" not in dish_ids
    assert "D0007" not in dish_ids

    # Unknown restaurant
    is_err, not_found = _call_tool(client, "get_menu", {"restaurant_id": "R999"}, token=token)
    assert is_err and not_found["code"] == "RESTAURANT_NOT_FOUND"

    # Closed restaurant dish rejected
    is_err, closed = _call_tool(
        client, "add_to_cart", {"dish_id": "D0008", "quantity": 1}, token=token
    )
    assert is_err and closed["code"] == "RESTAURANT_CLOSED"

    # Diet violation rejected
    is_err, nonveg = _call_tool(
        client, "add_to_cart", {"dish_id": "D0005", "quantity": 1}, token=token
    )
    assert is_err and nonveg["code"] == "SAFETY_RESTRICTION_VIOLATION"

    # Allergen violation rejected
    is_err, allergen = _call_tool(
        client, "add_to_cart", {"dish_id": "D0003", "quantity": 1}, token=token
    )
    assert is_err and allergen["code"] == "SAFETY_RESTRICTION_VIOLATION"
    assert "peanuts" in allergen["error"].lower()

    # Invalid dish & quantity rejected
    is_err, bad_dish = _call_tool(
        client, "add_to_cart", {"dish_id": "D9999", "quantity": 1}, token=token
    )
    assert is_err and bad_dish["code"] == "DISH_NOT_FOUND"


def test_mcp_full_order_flow_isolation_expiry_and_high_value(
    client: TestClient, seeded_db: Session
) -> None:
    token_a = get_eval_token(client, diet="jain", city="Bengaluru", budget=5000)
    token_b = get_eval_token(client, diet="veg", city="Bengaluru", budget=1000)

    # Empty cart preview rejected
    is_err, empty = _call_tool(client, "preview_order", {}, token=token_a)
    assert is_err and empty["code"] == "EMPTY_CART"

    # Jain user blocked from non-Jain veg dish D0002
    is_err, jain_blk = _call_tool(
        client, "add_to_cart", {"dish_id": "D0002", "quantity": 1}, token=token_a
    )
    assert is_err and jain_blk["code"] == "SAFETY_RESTRICTION_VIOLATION"

    # Add Jain dish D0001 (₹220)
    is_err, cart = _call_tool(
        client, "add_to_cart", {"dish_id": "D0001", "quantity": 2}, token=token_a
    )
    assert not is_err and cart["pricing"]["subtotal"] == 440.0

    # User isolation: User B's cart is empty
    is_err, cart_b = _call_tool(client, "view_cart", {}, token=token_b)
    assert not is_err and cart_b["item_count"] == 0

    # Preview order -> generates confirmation_id
    is_err, prev1 = _call_tool(client, "preview_order", {}, token=token_a)
    assert not is_err
    cfm1 = prev1["confirmation_id"]
    assert cfm1.startswith("CFM-")

    # User B cannot use User A's confirmation_id
    is_err, hijack = _call_tool(
        client, "place_order", {"confirmation_id": cfm1}, token=token_b
    )
    assert is_err and hijack["code"] == "CONFIRMATION_USER_MISMATCH"

    # Force-expire cfm1 and verify rejection
    cfm_row = seeded_db.scalar(select(OrderConfirmation).where(OrderConfirmation.id == cfm1))
    cfm_row.expires_at = utc_now() - timedelta(minutes=1)
    seeded_db.commit()

    is_err, expired = _call_tool(
        client, "place_order", {"confirmation_id": cfm1}, token=token_a
    )
    assert is_err and expired["code"] == "CONFIRMATION_EXPIRED"

    # Fresh preview -> place order -> track -> cancel
    is_err, prev2 = _call_tool(client, "preview_order", {}, token=token_a)
    assert not is_err
    cfm2 = prev2["confirmation_id"]

    is_err, placed = _call_tool(
        client, "place_order", {"confirmation_id": cfm2}, token=token_a
    )
    assert not is_err and placed["status"] == "PLACED"
    order_id = placed["id"]

    # Reuse rejected
    is_err, reused = _call_tool(
        client, "place_order", {"confirmation_id": cfm2}, token=token_a
    )
    assert is_err and reused["code"] == "CONFIRMATION_ALREADY_USED"

    # User B cannot track or cancel User A's order
    is_err, track_b = _call_tool(client, "track_order", {"order_id": order_id}, token=token_b)
    assert is_err and track_b["code"] == "ORDER_NOT_FOUND"
    is_err, cancel_b = _call_tool(client, "cancel_order", {"order_id": order_id}, token=token_b)
    assert is_err and cancel_b["code"] == "ORDER_NOT_FOUND"

    # User A tracks & cancels successfully
    is_err, track_a = _call_tool(client, "track_order", {"order_id": order_id}, token=token_a)
    assert not is_err and track_a["status"] == "PLACED"

    is_err, cancelled = _call_tool(
        client, "cancel_order", {"order_id": order_id, "reason": "Test cancel"}, token=token_a
    )
    assert not is_err and cancelled["status"] == "CANCELLED"

    # High-value (> ₹2,000) order confirmation rule via MCP
    is_err, _ = _call_tool(
        client, "add_to_cart", {"dish_id": "D0006", "quantity": 1}, token=token_a
    )
    assert not is_err
    is_err, hv_prev = _call_tool(client, "preview_order", {}, token=token_a)
    assert not is_err and hv_prev["pricing"]["requires_high_value_confirmation"] is True

    is_err, hv_blocked = _call_tool(
        client,
        "place_order",
        {"confirmation_id": hv_prev["confirmation_id"], "confirm_high_value": False},
        token=token_a,
    )
    assert is_err and hv_blocked["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    is_err, hv_ok = _call_tool(
        client,
        "place_order",
        {"confirmation_id": hv_prev["confirmation_id"], "confirm_high_value": True},
        token=token_a,
    )
    assert not is_err and hv_ok["high_value_confirmed"] is True


def test_mcp_registered_user_token_works(client: TestClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "MCP User",
            "email": "mcpuser@example.com",
            "password": "password123",
            "city": "Bengaluru",
            "diet": "veg",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]

    is_err, cart = _call_tool(client, "view_cart", {}, token=token)
    assert not is_err and cart["item_count"] == 0
