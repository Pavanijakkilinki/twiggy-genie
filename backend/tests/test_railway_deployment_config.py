"""Tests for Railway single-service deployment config, MCP host security, and SPA serving."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_mcp_allowed_hosts_and_origins_support_railway_domain() -> None:
    s = Settings(
        RAILWAY_PUBLIC_DOMAIN="twiggy-genie-prod.up.railway.app",
        MCP_ALLOWED_HOSTS="custom.example.com",
        FRONTEND_BASE_URL="https://twiggy-genie-prod.up.railway.app",
        CORS_ORIGINS="https://twiggy-genie-prod.up.railway.app",
    )
    hosts = s.mcp_allowed_hosts_list
    assert "127.0.0.1" in hosts
    assert "localhost" in hosts
    assert "twiggy-genie-prod.up.railway.app" in hosts
    assert "custom.example.com" in hosts

    origins = s.mcp_allowed_origins_list
    assert "https://twiggy-genie-prod.up.railway.app" in origins
    assert "http://127.0.0.1:8000" in origins


def test_unknown_api_route_returns_json_404_not_html(client: TestClient) -> None:
    resp = client.get("/api/does-not-exist")
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert body["code"] == "NOT_FOUND"
    assert "/api/does-not-exist" in body["error"]


def test_spa_routes_serve_index_html_when_frontend_dist_exists() -> None:
    app_instance = create_app()
    with TestClient(app_instance) as test_client:
        root_resp = test_client.get("/")
        assert root_resp.status_code == 200
        # When frontend/dist exists (built locally), FastAPI serves index.html.
        # On API-only environments without frontend/dist, JSON metadata is returned.
        ctype = root_resp.headers["content-type"]
        if ctype.startswith("text/html"):
            for spa_path in ("/admin/login", "/owner/login", "/genie", "/orders"):
                r = test_client.get(spa_path)
                assert r.status_code == 200, spa_path
                assert "text/html" in r.headers["content-type"]
                assert "<div id=\"root\">" in r.text
            # Path traversal attempt must never leak files outside dist
            trav = test_client.get("/../../backend/app/config.py")
            assert "JWT_SECRET_KEY" not in trav.text
        else:
            assert ctype.startswith("application/json")
