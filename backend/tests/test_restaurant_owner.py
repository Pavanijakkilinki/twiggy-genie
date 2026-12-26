"""Tests for the Restaurant Owner Order Confirmation System & role-based security."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services.owner_service import seed_demo_owners
from tests.conftest import get_eval_token, make_auth_header


def _login_owner(client: TestClient, email: str, password: str = "Owner@123") -> dict:
    resp = client.post(
        "/api/owner/auth/login",
        json={"email": email, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _place_r001_order(client: TestClient, customer_headers: dict) -> dict:
    add = client.post(
        "/api/cart/items",
        json={"dish_id": "D0001", "quantity": 2},
        headers=customer_headers,
    )
    assert add.status_code == 200, add.text
    cfm = client.post("/api/orders/preview", headers=customer_headers).json()["confirmation_id"]
    placed = client.post(
        "/api/orders",
        json={"confirmation_id": cfm},
        headers=customer_headers,
    )
    assert placed.status_code == 201, placed.text
    return placed.json()


def test_owner_login_and_role_isolation(client: TestClient, seeded_db: Session) -> None:
    created, _ = seed_demo_owners(seeded_db)
    assert created >= 2

    # Invalid password rejected
    bad = client.post(
        "/api/owner/auth/login",
        json={"email": "owner.r001@twiggygenie.demo", "password": "wrong"},
    )
    assert bad.status_code == 401

    # Valid owner login returns scoped token + restaurant info
    auth = _login_owner(client, "owner.r001@twiggygenie.demo")
    owner_hdr = make_auth_header(auth["access_token"])
    assert auth["owner"]["restaurant_id"] == "R001"
    assert auth["owner"]["role"] == "owner"

    me = client.get("/api/owner/auth/me", headers=owner_hdr)
    assert me.status_code == 200
    assert me.json()["restaurant_id"] == "R001"

    # Owner token CANNOT access customer endpoints or /mcp
    assert client.get("/api/users/me", headers=owner_hdr).status_code == 403
    assert client.get("/api/cart", headers=owner_hdr).status_code == 403
    assert client.get("/api/orders", headers=owner_hdr).status_code == 403
    mcp_resp = client.post(
        "/mcp",
        headers={**owner_hdr, "Accept": "application/json, text/event-stream"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert mcp_resp.status_code == 403

    # Customer token CANNOT access owner endpoints
    cust_token = get_eval_token(client, diet="veg")
    cust_hdr = make_auth_header(cust_token)
    assert client.get("/api/owner/auth/me", headers=cust_hdr).status_code == 403
    assert client.get("/api/owner/orders", headers=cust_hdr).status_code == 403


def test_order_sent_to_correct_owner_accept_and_prevent_duplicate(
    client: TestClient, seeded_db: Session
) -> None:
    seed_demo_owners(seeded_db)
    cust_hdr = make_auth_header(get_eval_token(client, diet="veg"))
    r001_hdr = make_auth_header(_login_owner(client, "owner.r001@twiggygenie.demo")["access_token"])
    r002_hdr = make_auth_header(_login_owner(client, "owner.r002@twiggygenie.demo")["access_token"])

    # Customer places order at R001
    order = _place_r001_order(client, cust_hdr)
    assert order["status"] == "PLACED"
    assert order["confirmation_status"] == "PENDING_RESTAURANT_CONFIRMATION"
    assert "Waiting for confirmation" in order["status_message"]

    # Customer CANNOT accept their own order
    assert client.post(f"/api/orders/{order['id']}/advance-status", headers=cust_hdr).status_code == 403

    # R001 owner sees the new order with full customer & dish details
    r001_new = client.get("/api/owner/orders?bucket=new", headers=r001_hdr).json()
    assert r001_new["counts"]["new"] == 1
    assert r001_new["orders"][0]["id"] == order["id"]
    assert r001_new["orders"][0]["customer"]["name"]
    assert r001_new["orders"][0]["items"][0]["dish_id"] == "D0001"

    # R002 owner MUST NOT see or modify R001's order
    r002_all = client.get("/api/owner/orders?bucket=all", headers=r002_hdr).json()
    assert r002_all["orders"] == []
    assert client.get(f"/api/owner/orders/{order['id']}", headers=r002_hdr).status_code == 403
    assert client.post(f"/api/owner/orders/{order['id']}/accept", headers=r002_hdr).status_code == 403
    assert (
        client.post(
            f"/api/owner/orders/{order['id']}/reject",
            json={"reason": "Trying to hijack"},
            headers=r002_hdr,
        ).status_code
        == 403
    )

    # R001 owner accepts the order
    accepted = client.post(f"/api/owner/orders/{order['id']}/accept", headers=r001_hdr)
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "ACCEPTED"
    assert accepted.json()["owner_decision_at"] is not None

    # Duplicate acceptance / late rejection blocked with 409
    assert client.post(f"/api/owner/orders/{order['id']}/accept", headers=r001_hdr).status_code == 409
    assert (
        client.post(
            f"/api/owner/orders/{order['id']}/reject",
            json={"reason": "Out of stock"},
            headers=r001_hdr,
        ).status_code
        == 409
    )

    # Customer immediately sees ACCEPTED on tracking API
    tracked = client.get(f"/api/orders/{order['id']}", headers=cust_hdr).json()
    assert tracked["status"] == "ACCEPTED"
    assert tracked["confirmation_status"] == "ACCEPTED"


def test_owner_reject_requires_reason_updates_customer_and_blocks_duplicates(
    client: TestClient, seeded_db: Session
) -> None:
    seed_demo_owners(seeded_db)
    cust_hdr = make_auth_header(get_eval_token(client, diet="veg"))
    r001_hdr = make_auth_header(_login_owner(client, "owner.r001@twiggygenie.demo")["access_token"])

    order = _place_r001_order(client, cust_hdr)

    # Empty / missing reason rejected with 422
    assert (
        client.post(
            f"/api/owner/orders/{order['id']}/reject",
            json={"reason": "  "},
            headers=r001_hdr,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/owner/orders/{order['id']}/reject",
            json={},
            headers=r001_hdr,
        ).status_code
        == 422
    )

    # Valid rejection with reason
    rejected = client.post(
        f"/api/owner/orders/{order['id']}/reject",
        json={"reason": "Paneer out of stock tonight"},
        headers=r001_hdr,
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["rejection_reason"] == "Paneer out of stock tonight"

    # Duplicate reject or accept blocked
    assert (
        client.post(
            f"/api/owner/orders/{order['id']}/reject",
            json={"reason": "Second reject"},
            headers=r001_hdr,
        ).status_code
        == 409
    )
    assert client.post(f"/api/owner/orders/{order['id']}/accept", headers=r001_hdr).status_code == 409

    # Customer sees REJECTED status and exact rejection reason; cannot cancel or advance
    tracked = client.get(f"/api/orders/{order['id']}", headers=cust_hdr).json()
    assert tracked["status"] == "REJECTED"
    assert tracked["confirmation_status"] == "REJECTED"
    assert tracked["rejection_reason"] == "Paneer out of stock tonight"
    assert "Paneer out of stock tonight" in tracked["status_message"]
    assert client.post(f"/api/orders/{order['id']}/cancel", headers=cust_hdr).status_code == 400

    # Rejected bucket count updates accurately on owner dashboard
    rej_list = client.get("/api/owner/orders?bucket=rejected", headers=r001_hdr).json()
    assert rej_list["counts"]["rejected"] == 1
    assert rej_list["orders"][0]["id"] == order["id"]


def test_all_three_demo_owners_and_case_insensitive_login(
    client: TestClient, seeded_db: Session
) -> None:
    from app.models.restaurant import Restaurant
    from app.utils.rate_limit import owner_login_ip_limiter

    owner_login_ip_limiter.clear()
    # Add R004 inside this test so all 3 demo owners (R001, R002, R004) are seeded in the fixture DB
    seeded_db.add(
        Restaurant(
            id="R004",
            name="Test Royal Corner 4",
            city="Hyderabad",
            cuisine="Biryani",
            description="Test Hyderabad biryani restaurant.",
            lat=17.3850,
            lng=78.4867,
            rating=4.6,
            open_hours="11:00-23:00",
            is_open=True,
            price_band="medium",
        )
    )
    seeded_db.commit()
    created, _ = seed_demo_owners(seeded_db)
    assert created == 3

    expected = [
        ("owner.r001@twiggygenie.demo", "R001"),
        ("owner.r002@twiggygenie.demo", "R002"),
        ("owner.r004@twiggygenie.demo", "R004"),
    ]
    for email, rest_id in expected:
        resp = client.post(
            "/api/owner/auth/login",
            json={"email": email, "password": "Owner@123"},
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["owner"]["restaurant_id"] == rest_id

    # Case-insensitive email matching
    mixed = client.post(
        "/api/owner/auth/login",
        json={"email": "  OWNER.R001@TwiggyGenie.DEMO ", "password": "Owner@123"},
    )
    assert mixed.status_code == 200
    assert mixed.json()["owner"]["restaurant_id"] == "R001"

    # Non-existent email returns generic 401
    bad_email = client.post(
        "/api/owner/auth/login",
        json={"email": "nonexistent@twiggygenie.demo", "password": "Owner@123"},
    )
    assert bad_email.status_code == 401


def test_relative_sqlite_url_anchors_to_backend_dir() -> None:
    from app.config import BASE_DIR, Settings

    s = Settings(DATABASE_URL="sqlite:///./twiggy_genie.db")
    assert s.DATABASE_URL == f"sqlite:///{(BASE_DIR / 'twiggy_genie.db').resolve().as_posix()}"

    mem = Settings(DATABASE_URL="sqlite:///:memory:")
    assert mem.DATABASE_URL == "sqlite:///:memory:"


def test_forgot_password_reset_expiry_reuse_and_session_invalidation(
    client: TestClient, seeded_db: Session
) -> None:
    import hashlib
    from datetime import timedelta

    from sqlalchemy import select

    from app.models.owner import OwnerPasswordResetToken, RestaurantOwner
    from app.services.owner_service import issue_owner_reset_token
    from app.utils.rate_limit import (
        owner_forgot_email_limiter,
        owner_forgot_ip_limiter,
        owner_login_ip_limiter,
        owner_reset_ip_limiter,
    )
    from app.utils.security import utc_now

    for lim in (
        owner_login_ip_limiter,
        owner_forgot_ip_limiter,
        owner_forgot_email_limiter,
        owner_reset_ip_limiter,
    ):
        lim.clear()

    seed_demo_owners(seeded_db)

    # Customer token MUST be blocked from owner forgot-password & reset-password endpoints
    cust_hdr = make_auth_header(get_eval_token(client, diet="veg"))
    assert (
        client.post(
            "/api/owner/auth/forgot-password",
            json={"email": "owner.r001@twiggygenie.demo"},
            headers=cust_hdr,
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/owner/auth/reset-password",
            json={
                "token": "a" * 32,
                "new_password": "NewPassword@123",
                "confirm_password": "NewPassword@123",
            },
            headers=cust_hdr,
        ).status_code
        == 403
    )

    # Owner logs in first to obtain an active session token before password reset
    old_login = _login_owner(client, "owner.r001@twiggygenie.demo")
    old_hdr = make_auth_header(old_login["access_token"])
    assert client.get("/api/owner/auth/me", headers=old_hdr).status_code == 200

    # Forgot password returns identical generic non-enumerating response for registered vs unknown
    reg_resp = client.post(
        "/api/owner/auth/forgot-password",
        json={"email": "owner.r001@twiggygenie.demo"},
    )
    unk_resp = client.post(
        "/api/owner/auth/forgot-password",
        json={"email": "doesnotexist@twiggygenie.demo"},
    )
    assert reg_resp.status_code == 200
    assert unk_resp.status_code == 200
    assert reg_resp.json()["message"] == unk_resp.json()["message"]
    assert reg_resp.json()["email_configured"] is False
    assert "token" not in reg_resp.text.lower() or "reset token was prepared" in reg_resp.text.lower()
    assert reg_resp.json()["delivery_notice"]

    # Issue two tokens directly to verify old token invalidation + hash-only storage
    owner_row = seeded_db.scalar(
        select(RestaurantOwner).where(RestaurantOwner.email == "owner.r001@twiggygenie.demo")
    )
    raw_old, _ = issue_owner_reset_token(seeded_db, owner_row, requested_ip="test")
    raw_new, _ = issue_owner_reset_token(seeded_db, owner_row, requested_ip="test")

    # Raw token MUST NOT be stored in SQLite (only SHA-256 hash)
    new_hash = hashlib.sha256(raw_new.encode("utf-8")).hexdigest()
    tok_row = seeded_db.scalar(
        select(OwnerPasswordResetToken).where(OwnerPasswordResetToken.token_hash == new_hash)
    )
    assert tok_row is not None
    assert tok_row.token_hash != raw_new

    # Previous token was invalidated when the new token was created
    inval_resp = client.post(
        "/api/owner/auth/reset-password",
        json={
            "token": raw_old,
            "new_password": "NewPassword@123",
            "confirm_password": "NewPassword@123",
        },
    )
    assert inval_resp.status_code == 400
    assert inval_resp.json()["code"] == "RESET_TOKEN_INVALIDATED"

    # Password mismatch and weak password rejected with 422
    mismatch = client.post(
        "/api/owner/auth/reset-password",
        json={
            "token": raw_new,
            "new_password": "NewPassword@123",
            "confirm_password": "DifferentPassword@123",
        },
    )
    assert mismatch.status_code == 422

    weak = client.post(
        "/api/owner/auth/reset-password",
        json={
            "token": raw_new,
            "new_password": "weak",
            "confirm_password": "weak",
        },
    )
    assert weak.status_code == 422

    # Valid reset succeeds
    ok = client.post(
        "/api/owner/auth/reset-password",
        json={
            "token": raw_new,
            "new_password": "NewPassword@123",
            "confirm_password": "NewPassword@123",
        },
    )
    assert ok.status_code == 200

    # Token reuse is blocked
    reuse = client.post(
        "/api/owner/auth/reset-password",
        json={
            "token": raw_new,
            "new_password": "AnotherPassword@123",
            "confirm_password": "AnotherPassword@123",
        },
    )
    assert reuse.status_code == 400
    assert reuse.json()["code"] == "RESET_TOKEN_ALREADY_USED"

    # Existing owner JWT session issued before reset is immediately invalidated!
    old_session = client.get("/api/owner/auth/me", headers=old_hdr)
    assert old_session.status_code == 401
    assert old_session.json()["code"] == "SESSION_INVALIDATED"

    # Old password fails; new password succeeds
    assert (
        client.post(
            "/api/owner/auth/login",
            json={"email": "owner.r001@twiggygenie.demo", "password": "Owner@123"},
        ).status_code
        == 401
    )
    new_login = client.post(
        "/api/owner/auth/login",
        json={"email": "owner.r001@twiggygenie.demo", "password": "NewPassword@123"},
    )
    assert new_login.status_code == 200

    # Expired token rejected
    raw_exp, _ = issue_owner_reset_token(seeded_db, owner_row, requested_ip="test")
    exp_hash = hashlib.sha256(raw_exp.encode("utf-8")).hexdigest()
    exp_row = seeded_db.scalar(
        select(OwnerPasswordResetToken).where(OwnerPasswordResetToken.token_hash == exp_hash)
    )
    exp_row.expires_at = utc_now() - timedelta(minutes=1)
    seeded_db.commit()

    exp_resp = client.post(
        "/api/owner/auth/reset-password",
        json={
            "token": raw_exp,
            "new_password": "ThirdPassword@123",
            "confirm_password": "ThirdPassword@123",
        },
    )
    assert exp_resp.status_code == 400
    assert exp_resp.json()["code"] == "RESET_TOKEN_EXPIRED"


def test_owner_forgot_password_rate_limiting(
    client: TestClient, seeded_db: Session
) -> None:
    from app.utils.rate_limit import owner_forgot_email_limiter, owner_forgot_ip_limiter

    owner_forgot_ip_limiter.clear()
    owner_forgot_email_limiter.clear()
    seed_demo_owners(seeded_db)

    # Email limit is 3 per 15 min
    for _ in range(3):
        r = client.post(
            "/api/owner/auth/forgot-password",
            json={"email": "owner.r002@twiggygenie.demo"},
        )
        assert r.status_code == 200

    blocked = client.post(
        "/api/owner/auth/forgot-password",
        json={"email": "owner.r002@twiggygenie.demo"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "RATE_LIMITED"
    assert "retry-after" in {k.lower() for k in blocked.headers}


def test_complete_manual_owner_status_workflow_and_isolation(
    client: TestClient, seeded_db: Session
) -> None:
    """End-to-end verification:
    1. Customer places order -> PLACED
    2. R001 owner logs in
    3. Accept -> ACCEPTED (customer tracking reflects immediately)
    4. Start Preparing -> PREPARING (duplicate -> 409, skip -> 400)
    5. Mark as Out for Delivery -> OUT_FOR_DELIVERY
    6. Mark as Delivered -> DELIVERED (further updates rejected)
    7. R002 owner cannot update R001's order at any stage
    """
    from app.utils.rate_limit import owner_login_ip_limiter

    owner_login_ip_limiter.clear()
    seed_demo_owners(seeded_db)

    cust_hdr = make_auth_header(get_eval_token(client, diet="veg"))
    r001_hdr = make_auth_header(_login_owner(client, "owner.r001@twiggygenie.demo")["access_token"])
    r002_hdr = make_auth_header(_login_owner(client, "owner.r002@twiggygenie.demo")["access_token"])

    # 1. Customer places order
    order = _place_r001_order(client, cust_hdr)
    oid = order["id"]
    assert order["status"] == "PLACED"

    # Cross-restaurant owner blocked
    assert (
        client.post(
            f"/api/owner/orders/{oid}/advance-status",
            json={"next_status": "ACCEPTED"},
            headers=r002_hdr,
        ).status_code
        == 403
    )

    # 3. Accept
    r_acc = client.post(f"/api/owner/orders/{oid}/accept", headers=r001_hdr)
    assert r_acc.status_code == 200
    assert r_acc.json()["status"] == "ACCEPTED"
    assert client.get(f"/api/orders/{oid}", headers=cust_hdr).json()["status"] == "ACCEPTED"

    # Duplicate ACCEPTED -> 409; skipping directly to DELIVERED -> 400
    dup_acc = client.post(
        f"/api/owner/orders/{oid}/advance-status",
        json={"next_status": "ACCEPTED"},
        headers=r001_hdr,
    )
    assert dup_acc.status_code == 409
    assert dup_acc.json()["code"] == "DUPLICATE_STATUS_UPDATE"

    skip = client.post(
        f"/api/owner/orders/{oid}/advance-status",
        json={"next_status": "DELIVERED"},
        headers=r001_hdr,
    )
    assert skip.status_code == 400
    assert skip.json()["code"] == "INVALID_STATUS_TRANSITION"

    # 4. Start Preparing -> 5. Out for Delivery -> 6. Delivered
    for target in ("PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"):
        # R002 still blocked at every stage
        assert (
            client.post(
                f"/api/owner/orders/{oid}/advance-status",
                json={"next_status": target},
                headers=r002_hdr,
            ).status_code
            == 403
        )
        # Customer still blocked from updating status
        assert (
            client.post(
                f"/api/orders/{oid}/advance-status",
                json={"next_status": target},
                headers=cust_hdr,
            ).status_code
            == 403
        )
        upd = client.post(
            f"/api/owner/orders/{oid}/advance-status",
            json={"next_status": target},
            headers=r001_hdr,
        )
        assert upd.status_code == 200, upd.text
        assert upd.json()["status"] == target

        # Customer Orders page API immediately reflects latest status + updated_at
        cust_track = client.get(f"/api/orders/{oid}", headers=cust_hdr).json()
        assert cust_track["status"] == target
        assert cust_track["updated_at"]

        # Duplicate click on same target rejected
        if target != "DELIVERED":
            dup = client.post(
                f"/api/owner/orders/{oid}/advance-status",
                json={"next_status": target},
                headers=r001_hdr,
            )
            assert dup.status_code == 409
            assert dup.json()["code"] == "DUPLICATE_STATUS_UPDATE"

    # Delivered is terminal — cannot advance or reject
    assert (
        client.post(
            f"/api/owner/orders/{oid}/advance-status",
            json={"next_status": "DELIVERED"},
            headers=r001_hdr,
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/owner/orders/{oid}/reject",
            json={"reason": "Too late"},
            headers=r001_hdr,
        ).status_code
        == 409
    )

    # Completed bucket count updated accurately
    done = client.get("/api/owner/orders?bucket=completed", headers=r001_hdr).json()
    assert done["counts"]["completed"] == 1
    assert done["orders"][0]["id"] == oid


def test_seed_all_restaurant_owners_idempotent_and_multi_restaurant_routing(
    client: TestClient, seeded_db: Session
) -> None:
    from app.services.owner_service import seed_all_restaurant_owners
    from app.utils.rate_limit import owner_login_ip_limiter

    owner_login_ip_limiter.clear()

    # Seed once -> creates owners for ALL restaurants in DB (R001, R002, R003)
    created_1, skipped_1 = seed_all_restaurant_owners(seeded_db)
    assert created_1 == 3
    assert skipped_1 == 0

    # Re-run -> strictly idempotent (zero duplicates, zero overwrites)
    created_2, skipped_2 = seed_all_restaurant_owners(seeded_db)
    assert created_2 == 0
    assert skipped_2 == 3

    # Customer places order at R001 and logs into R001 owner -> visible in New Orders
    cust_hdr = make_auth_header(get_eval_token(client, diet="veg"))
    order_r001 = _place_r001_order(client, cust_hdr)

    r001_hdr = make_auth_header(_login_owner(client, "owner.r001@twiggygenie.demo")["access_token"])
    r003_hdr = make_auth_header(_login_owner(client, "owner.r003@twiggygenie.demo")["access_token"])

    r001_new = client.get("/api/owner/orders?bucket=new", headers=r001_hdr).json()
    assert r001_new["counts"]["new"] == 1
    assert r001_new["orders"][0]["id"] == order_r001["id"]
    assert r001_new["orders"][0]["status"] == "PLACED"

    # R003 owner sees ZERO orders and gets 403 trying to read/accept R001's order
    r003_new = client.get("/api/owner/orders?bucket=all", headers=r003_hdr).json()
    assert r003_new["orders"] == []
    assert client.get(f"/api/owner/orders/{order_r001['id']}", headers=r003_hdr).status_code == 403
    assert client.post(f"/api/owner/orders/{order_r001['id']}/accept", headers=r003_hdr).status_code == 403


def test_city_restaurant_owner_login_wizard_and_mismatch_protection(
    client: TestClient, seeded_db: Session
) -> None:
    """Verify dynamic City -> Restaurant directory and strict restaurant-scoped owner login."""
    from app.models.restaurant import Restaurant
    from app.services.owner_service import seed_all_restaurant_owners
    from app.utils.rate_limit import owner_login_ip_limiter

    owner_login_ip_limiter.clear()

    # Add remaining cities so all 6 required cities exist in the ephemeral test DB
    extra = [
        ("R004", "Test Hyd Kitchen", "Hyderabad"),
        ("R005", "Test Delhi Spice", "Delhi"),
        ("R006", "Test Chennai Cafe", "Chennai"),
        ("R007", "Test Pune Bites", "Pune"),
    ]
    for rid, name, city in extra:
        seeded_db.add(
            Restaurant(
                id=rid,
                name=name,
                city=city,
                cuisine="Indian",
                description="Test restaurant.",
                lat=12.9,
                lng=77.6,
                rating=4.5,
                open_hours="09:00-22:00",
                is_open=True,
                price_band="medium",
            )
        )
    seeded_db.commit()
    seed_all_restaurant_owners(seeded_db)

    # 1. All 6 cities returned dynamically in expected display order
    cities_resp = client.get("/api/owner/directory/cities")
    assert cities_resp.status_code == 200
    cities_data = cities_resp.json()
    assert [c["city"] for c in cities_data] == [
        "Hyderabad",
        "Bengaluru",
        "Mumbai",
        "Delhi",
        "Chennai",
        "Pune",
    ]
    assert all(c["restaurant_count"] >= 1 for c in cities_data)

    # 2. Dynamic city filtering returns ONLY that city's restaurants and NO sensitive fields
    blr_resp = client.get("/api/owner/directory/restaurants?city=Bengaluru")
    assert blr_resp.status_code == 200
    blr_items = blr_resp.json()
    assert {r["id"] for r in blr_items} == {"R001", "R002"}
    for item in blr_items:
        assert set(item.keys()) == {
            "id",
            "name",
            "city",
            "has_active_owner",
            "has_pending_claim",
            "is_demo_only",
        }
        assert item["city"] == "Bengaluru"
        assert "email" not in item
        assert "password" not in item

    hyd_resp = client.get("/api/owner/directory/restaurants?city=hyderabad")
    assert hyd_resp.status_code == 200
    assert {r["id"] for r in hyd_resp.json()} == {"R004"}

    # 3. Valid owner login matching selected restaurant succeeds (case-insensitive restaurant_id)
    ok_resp = client.post(
        "/api/owner/auth/login",
        json={
            "email": "owner.r001@twiggygenie.demo",
            "password": "Owner@123",
            "restaurant_id": "r001",
        },
    )
    assert ok_resp.status_code == 200, ok_resp.text
    assert ok_resp.json()["owner"]["restaurant_id"] == "R001"

    # 4. Cross-restaurant login blocked with exact required message!
    wrong_rest = client.post(
        "/api/owner/auth/login",
        json={
            "email": "owner.r001@twiggygenie.demo",
            "password": "Owner@123",
            "restaurant_id": "R004",
        },
    )
    assert wrong_rest.status_code == 403
    assert wrong_rest.json()["code"] == "OWNER_RESTAURANT_MISMATCH"
    assert wrong_rest.json()["error"] == "This account is not authorized for the selected restaurant."

    # 5. Wrong password & unknown email return identical non-enumerating 403 message
    wrong_pw = client.post(
        "/api/owner/auth/login",
        json={
            "email": "owner.r001@twiggygenie.demo",
            "password": "WrongPassword!",
            "restaurant_id": "R001",
        },
    )
    assert wrong_pw.status_code == 403
    assert wrong_pw.json()["error"] == "This account is not authorized for the selected restaurant."

    unknown_email = client.post(
        "/api/owner/auth/login",
        json={
            "email": "nobody@twiggygenie.demo",
            "password": "Owner@123",
            "restaurant_id": "R001",
        },
    )
    assert unknown_email.status_code == 403
    assert unknown_email.json()["error"] == "This account is not authorized for the selected restaurant."

    # 6. Fake / non-existent restaurant_id rejected cleanly
    fake_rest = client.post(
        "/api/owner/auth/login",
        json={
            "email": "owner.r001@twiggygenie.demo",
            "password": "Owner@123",
            "restaurant_id": "R999",
        },
    )
    assert fake_rest.status_code == 403
    assert fake_rest.json()["error"] == "This account is not authorized for the selected restaurant."


def test_first_time_owner_registration_email_verify_admin_approval_and_isolation(
    client: TestClient, seeded_db: Session, monkeypatch
) -> None:
    """Complete verification of individual owner onboarding with zero shared passwords."""
    import hashlib
    from sqlalchemy import select

    from app.config import get_settings
    from app.models.owner import OwnerEmailVerification, RestaurantOwner
    from app.services.owner_service import issue_owner_email_verification, seed_demo_owners
    from app.utils.rate_limit import (
        admin_login_ip_limiter,
        owner_login_ip_limiter,
        owner_register_ip_limiter,
        owner_verify_ip_limiter,
    )

    for lim in (
        admin_login_ip_limiter,
        owner_login_ip_limiter,
        owner_register_ip_limiter,
        owner_verify_ip_limiter,
    ):
        lim.clear()

    settings = get_settings()
    monkeypatch.setattr(settings, "ADMIN_EMAIL", "admin@twiggygenie.com")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "SuperAdmin#2026")

    # Seed legacy demo owner for R001 to verify safe migration/replacement (never deleted!)
    seed_demo_owners(seeded_db)

    # 1. Owner A registers for R001 with personal email + strong unique password
    reg_a = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R001",
            "full_name": "Priya Nair",
            "email": "priya@chaathub.in",
            "password": "PriyaStrong#2026",
            "confirm_password": "PriyaStrong#2026",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    assert reg_a.json()["approval_status"] == "PENDING_EMAIL_VERIFICATION"
    assert reg_a.json()["email_verified"] is False
    # Never expose OTPs or tokens in HTTP response!
    assert "otp" not in reg_a.json()
    assert "token" not in reg_a.json()

    # Duplicate email or competing claim on R001 rejected with 409
    assert (
        client.post(
            "/api/owner/auth/register",
            json={
                "restaurant_id": "R003",
                "full_name": "Dup Email",
                "email": "priya@chaathub.in",
                "password": "OtherStrong#2026",
                "confirm_password": "OtherStrong#2026",
            },
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/owner/auth/register",
            json={
                "restaurant_id": "R001",
                "full_name": "Hijacker",
                "email": "hijack@evil.com",
                "password": "HijackStrong#2026",
                "confirm_password": "HijackStrong#2026",
            },
        ).status_code
        == 409
    )

    # Unverified owner CANNOT log in!
    unver_login = client.post(
        "/api/owner/auth/login",
        json={
            "email": "priya@chaathub.in",
            "password": "PriyaStrong#2026",
            "restaurant_id": "R001",
        },
    )
    assert unver_login.status_code == 403
    assert unver_login.json()["code"] == "EMAIL_NOT_VERIFIED"

    # Unverified owner CANNOT use forgot-password either
    # (Returns generic 200 without creating a reset token)
    fp = client.post("/api/owner/auth/forgot-password", json={"email": "priya@chaathub.in"})
    assert fp.status_code == 200

    # Verify stored OTP/link are hashed (never plaintext)
    owner_a = seeded_db.scalar(select(RestaurantOwner).where(RestaurantOwner.email == "priya@chaathub.in"))
    otp_a, _ = issue_owner_email_verification(seeded_db, owner_a)
    ver_row = seeded_db.scalar(
        select(OwnerEmailVerification)
        .where(OwnerEmailVerification.owner_id == owner_a.id, OwnerEmailVerification.is_invalidated.is_(False))
    )
    assert ver_row is not None
    assert ver_row.otp_hash != otp_a
    assert ver_row.otp_hash == hashlib.sha256(f"{owner_a.id}:{otp_a}".encode("utf-8")).hexdigest()

    # Wrong OTP fails
    assert (
        client.post(
            "/api/owner/auth/verify-email",
            json={"email": "priya@chaathub.in", "otp": "000000" if otp_a != "000000" else "111111"},
        ).status_code
        == 400
    )

    # Correct OTP verifies email -> moves to PENDING_ADMIN_APPROVAL (still CANNOT log in!)
    ver_ok = client.post(
        "/api/owner/auth/verify-email",
        json={"email": "priya@chaathub.in", "otp": otp_a},
    )
    assert ver_ok.status_code == 200
    assert ver_ok.json()["email_verified"] is True
    assert ver_ok.json()["approval_status"] == "PENDING_ADMIN_APPROVAL"

    pending_login = client.post(
        "/api/owner/auth/login",
        json={
            "email": "priya@chaathub.in",
            "password": "PriyaStrong#2026",
            "restaurant_id": "R001",
        },
    )
    assert pending_login.status_code == 403
    assert pending_login.json()["code"] == "PENDING_ADMIN_APPROVAL"

    # Owner B registers for R003 with a completely DIFFERENT password & verifies via link token
    reg_b = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R003",
            "full_name": "Arjun Mehta",
            "email": "arjun@coastalkitchen.in",
            "password": "ArjunUnique!999",
            "confirm_password": "ArjunUnique!999",
        },
    )
    assert reg_b.status_code == 201
    owner_b = seeded_db.scalar(select(RestaurantOwner).where(RestaurantOwner.email == "arjun@coastalkitchen.in"))
    _otp_b, link_b = issue_owner_email_verification(seeded_db, owner_b)
    raw_link_token_b = link_b.split("token=")[-1]
    assert (
        client.post("/api/owner/auth/verify-email", json={"token": raw_link_token_b}).status_code
        == 200
    )

    # Customer & Owner tokens CANNOT access Admin approval endpoints
    cust_hdr = make_auth_header(get_eval_token(client, diet="veg"))
    assert client.get("/api/admin/owner-registrations", headers=cust_hdr).status_code == 403
    assert (
        client.post(
            f"/api/admin/owner-registrations/{owner_a.id}/approve", headers=cust_hdr
        ).status_code
        == 403
    )

    # Admin logs in and approves BOTH Priya (R001) and Arjun (R003)
    admin_tok = client.post(
        "/api/admin/auth/login",
        json={"email": "admin@twiggygenie.com", "password": "SuperAdmin#2026"},
    ).json()["access_token"]
    admin_hdr = make_auth_header(admin_tok)

    pending_list = client.get("/api/admin/owner-registrations?status=pending", headers=admin_hdr).json()
    assert {r["email"] for r in pending_list} == {"priya@chaathub.in", "arjun@coastalkitchen.in"}

    app_a = client.post(f"/api/admin/owner-registrations/{owner_a.id}/approve", headers=admin_hdr)
    assert app_a.status_code == 200
    assert app_a.json()["approval_status"] == "APPROVED"

    app_b = client.post(f"/api/admin/owner-registrations/{owner_b.id}/approve", headers=admin_hdr)
    assert app_b.status_code == 200

    # Legacy demo owner for R001 was safely deactivated (NOT deleted!) when Priya was approved
    demo_r001 = seeded_db.scalar(
        select(RestaurantOwner).where(RestaurantOwner.email == "owner.r001@twiggygenie.demo")
    )
    assert demo_r001 is not None
    assert demo_r001.is_active is False

    # Already-approved R001 blocks any future registration claim!
    assert (
        client.post(
            "/api/owner/auth/register",
            json={
                "restaurant_id": "R001",
                "full_name": "Late Claimer",
                "email": "late@claim.com",
                "password": "LateStrong#2026",
                "confirm_password": "LateStrong#2026",
            },
        ).status_code
        == 409
    )

    # Priya & Arjun log in with their OWN unique passwords — cross-restaurant login blocked
    tok_a = client.post(
        "/api/owner/auth/login",
        json={"email": "priya@chaathub.in", "password": "PriyaStrong#2026", "restaurant_id": "R001"},
    ).json()["access_token"]
    tok_b = client.post(
        "/api/owner/auth/login",
        json={"email": "arjun@coastalkitchen.in", "password": "ArjunUnique!999", "restaurant_id": "R003"},
    ).json()["access_token"]
    assert (
        client.post(
            "/api/owner/auth/login",
            json={"email": "priya@chaathub.in", "password": "Owner@123", "restaurant_id": "R001"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/owner/auth/login",
            json={"email": "priya@chaathub.in", "password": "PriyaStrong#2026", "restaurant_id": "R003"},
        ).status_code
        == 403
    )

    # Order isolation: customer places order at R001 -> Priya sees it, Arjun gets 403!
    order = _place_r001_order(client, cust_hdr)
    assert len(client.get("/api/owner/orders?bucket=new", headers=make_auth_header(tok_a)).json()["orders"]) == 1
    assert client.get("/api/owner/orders?bucket=all", headers=make_auth_header(tok_b)).json()["orders"] == []
    assert client.get(f"/api/owner/orders/{order['id']}", headers=make_auth_header(tok_b)).status_code == 403

    # Admin rejection flow (required reason) blocks rejected applicant from logging in
    reg_rej = client.post(
        "/api/owner/auth/register",
        json={
            "restaurant_id": "R002",
            "full_name": "Fake Owner",
            "email": "fake@r002.com",
            "password": "FakeStrong#2026",
            "confirm_password": "FakeStrong#2026",
        },
    )
    assert reg_rej.status_code == 201
    fake_owner = seeded_db.scalar(select(RestaurantOwner).where(RestaurantOwner.email == "fake@r002.com"))
    assert client.post(f"/api/admin/owner-registrations/{fake_owner.id}/reject", json={"reason": "Invalid proof"}, headers=admin_hdr).status_code == 200
    rej_login = client.post(
        "/api/owner/auth/login",
        json={"email": "fake@r002.com", "password": "FakeStrong#2026", "restaurant_id": "R002"},
    )
    assert rej_login.status_code == 403
    assert rej_login.json()["code"] == "REGISTRATION_REJECTED"
    assert "Invalid proof" in rej_login.json()["error"]





