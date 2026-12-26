"""Regression tests for structured error handling, CORS, and frontend onboarding flows."""

from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import create_app
from tests.conftest import get_eval_token, make_auth_header


def test_unhandled_exception_returns_structured_json_500() -> None:
    app = create_app()

    @app.get("/_test_boom")
    def _boom() -> None:
        raise RuntimeError("Simulated unexpected crash")

    with TestClient(app, raise_server_exceptions=False) as test_client:
        resp = test_client.get("/_test_boom")
        assert resp.status_code == 500
        body = resp.json()
        assert body["code"] == "INTERNAL_SERVER_ERROR"
        assert "Internal server error" in body["error"]
        assert body["details"]["path"] == "/_test_boom"
        # Must not leak raw Python traceback
        assert "Traceback" not in resp.text


def test_cors_allows_both_localhost_and_127_vite_origins(client: TestClient) -> None:
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        resp = client.options(
            "/api/auth/login",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,authorization",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == origin


def test_register_dashboard_bootstrap_flow_no_500(client: TestClient) -> None:
    # Exact payload shape sent by frontend AuthPage.tsx
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Frontend User",
            "email": "fe_user@example.com",
            "password": "password123",
            "city": "Bengaluru",
            "delivery_address": "Bengaluru Default Address",
            "diet": "veg",
            "allergens": ["peanut"],
            "default_budget": 500,
        },
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    headers = make_auth_header(token)

    # All requests fired immediately by AuthContext + HomePage after signup
    assert client.get("/api/users/me", headers=headers).status_code == 200
    assert client.get("/api/cart", headers=headers).status_code == 200
    assert client.get("/api/orders", headers=headers).status_code == 200
    assert (
        client.get(
            "/api/restaurants",
            params={"city": "Bengaluru", "is_open": True, "limit": 6},
            headers=headers,
        ).status_code
        == 200
    )
    assert client.get("/api/chat/status").status_code == 200

    # Login works with newly registered account
    login = client.post(
        "/api/auth/login",
        json={"email": "fe_user@example.com", "password": "password123"},
    )
    assert login.status_code == 200
    assert login.json()["access_token"]


def test_chat_placeholder_groq_key_returns_graceful_503(
    client: TestClient, monkeypatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "GROQ_API_KEY", "your_groq_api_key_here")
    monkeypatch.setattr(settings, "FALLBACK_API_KEY", "")

    status = client.get("/api/chat/status")
    assert status.status_code == 200
    assert status.json()["configured"] is False

    token = get_eval_token(client, diet="veg")
    resp = client.post(
        "/api/chat",
        json={"message": "Find veg dishes", "history": []},
        headers=make_auth_header(token),
    )
    assert resp.status_code == 503
    assert resp.json()["code"] == "AI_NOT_CONFIGURED"
    assert "GROQ_API_KEY" in resp.json()["error"]
