"""Authentication, profile management, and evaluation token tests."""

from fastapi.testclient import TestClient

from tests.conftest import make_auth_header


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["catalog"]["restaurants"] == 3
    assert body["catalog"]["dishes"] == 9


def test_user_registration_and_duplicate_rejection(client: TestClient) -> None:
    payload = {
        "name": "Asha Kumar",
        "email": "asha@example.com",
        "password": "securepassword123",
        "city": "Bengaluru",
        "delivery_address": "12 MG Road, Bengaluru",
        "diet": "veg",
        "allergens": ["Peanuts"],
        "default_budget": 600,
    }
    resp = client.post("/api/auth/register", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "asha@example.com"
    assert data["user"]["allergens"] == ["peanuts"]
    assert "hashed_password" not in data["user"]

    # Duplicate email rejected
    dup = client.post("/api/auth/register", json=payload)
    assert dup.status_code == 409
    assert dup.json()["code"] == "EMAIL_ALREADY_EXISTS"


def test_user_login_valid_and_invalid(client: TestClient) -> None:
    client.post(
        "/api/auth/register",
        json={
            "name": "Rohan",
            "email": "rohan@example.com",
            "password": "mypassword123",
            "city": "Mumbai",
        },
    )

    good = client.post(
        "/api/auth/login",
        json={"email": "rohan@example.com", "password": "mypassword123"},
    )
    assert good.status_code == 200
    assert good.json()["access_token"]

    bad = client.post(
        "/api/auth/login",
        json={"email": "rohan@example.com", "password": "wrongpassword"},
    )
    assert bad.status_code == 401
    assert bad.json()["code"] == "INVALID_CREDENTIALS"


def test_profile_retrieval_update_and_address_management(client: TestClient) -> None:
    reg = client.post(
        "/api/auth/register",
        json={
            "name": "Meera",
            "email": "meera@example.com",
            "password": "password123",
            "city": "Bengaluru",
            "diet": "veg",
        },
    )
    headers = make_auth_header(reg.json()["access_token"])

    profile = client.get("/api/users/me", headers=headers)
    assert profile.status_code == 200
    assert profile.json()["diet"] == "veg"

    updated = client.put(
        "/api/users/me",
        headers=headers,
        json={"diet": "jain", "allergens": ["dairy"], "default_budget": 450},
    )
    assert updated.status_code == 200
    assert updated.json()["diet"] == "jain"
    assert updated.json()["allergens"] == ["dairy"]
    assert updated.json()["default_budget"] == 450

    addr = client.put(
        "/api/users/me/address",
        headers=headers,
        json={
            "delivery_address": "100 Indiranagar 100ft Rd",
            "city": "Bengaluru",
            "delivery_lat": 12.9784,
            "delivery_lng": 77.6408,
        },
    )
    assert addr.status_code == 200
    assert addr.json()["delivery_address"] == "100 Indiranagar 100ft Rd"
    assert addr.json()["delivery_lat"] == 12.9784


def test_eval_token_creates_fresh_isolated_users(client: TestClient) -> None:
    payload = {
        "diet": "veg",
        "allergens": ["peanuts"],
        "city": "Bengaluru",
        "budget": 500,
    }
    r1 = client.post("/api/eval/token", json=payload)
    r2 = client.post("/api/eval/token", json=payload)
    assert r1.status_code == 200
    assert r2.status_code == 200

    t1 = r1.json()["token"]
    t2 = r2.json()["token"]
    assert t1 and t2 and t1 != t2

    p1 = client.get("/api/users/me", headers=make_auth_header(t1)).json()
    p2 = client.get("/api/users/me", headers=make_auth_header(t2)).json()
    assert p1["id"] != p2["id"]
    assert p1["is_eval_user"] is True
    assert p1["diet"] == "veg"
    assert p1["allergens"] == ["peanuts"]
    assert p1["city"] == "Bengaluru"
    assert p1["default_budget"] == 500

    # Invalid diet value must be rejected
    bad = client.post(
        "/api/eval/token",
        json={"diet": "carnivore", "allergens": [], "city": "Bengaluru", "budget": 500},
    )
    assert bad.status_code == 422
