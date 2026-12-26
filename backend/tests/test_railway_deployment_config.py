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


def test_resolve_mcp_url_prevents_http_301_redirects_on_railway(monkeypatch) -> None:
    from types import SimpleNamespace
    from app.config import get_settings
    from app.routes.chat import resolve_mcp_url

    settings = get_settings()

    def _fake_request(base_url: str, headers: dict[str, str] | None = None):
        return SimpleNamespace(base_url=base_url, headers=headers or {})

    # 1. Railway with PORT set -> local loopback (no edge proxy 301 redirect)
    monkeypatch.setattr(settings, "MCP_SERVER_URL", "http://127.0.0.1:8000/mcp")
    monkeypatch.setattr(settings, "RAILWAY_PUBLIC_DOMAIN", "twiggy-genie-production-6f353ff8.up.railway.app")
    monkeypatch.setenv("PORT", "8080")
    assert resolve_mcp_url(_fake_request("http://twiggy-genie-production-6f353ff8.up.railway.app/")) == "http://127.0.0.1:8080/mcp"

    # 2. Railway without PORT -> HTTPS public domain (never plain http://)
    monkeypatch.delenv("PORT", raising=False)
    assert (
        resolve_mcp_url(_fake_request("http://twiggy-genie-production-6f353ff8.up.railway.app/"))
        == "https://twiggy-genie-production-6f353ff8.up.railway.app/mcp"
    )

    # 3. Non-Railway reverse proxy with X-Forwarded-Proto: https -> upgrades http:// to https://
    monkeypatch.setattr(settings, "RAILWAY_PUBLIC_DOMAIN", "")
    assert (
        resolve_mcp_url(
            _fake_request(
                "http://example.com/",
                headers={"x-forwarded-proto": "https"},
            )
        )
        == "https://example.com/mcp"
    )

    # 4. Explicit MCP_SERVER_URL with trailing slash /mcp/ -> stripped to /mcp
    monkeypatch.setattr(settings, "MCP_SERVER_URL", "https://twiggy-genie-production-6f353ff8.up.railway.app/mcp/")
    assert resolve_mcp_url(_fake_request("http://example.com/")) == "https://twiggy-genie-production-6f353ff8.up.railway.app/mcp"

    # 5. Local development / TestClient -> preserved cleanly
    monkeypatch.setattr(settings, "MCP_SERVER_URL", "http://127.0.0.1:8000/mcp")
    assert resolve_mcp_url(_fake_request("http://testserver/")) == "http://testserver/mcp"

