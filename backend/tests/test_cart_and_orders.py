"""Cart CRUD, confirmation security, order lifecycle, and user isolation tests."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order import OrderConfirmation
from app.utils.security import utc_now
from tests.conftest import get_eval_token, make_auth_header


def test_cart_crud_and_totals(client: TestClient) -> None:
    token = get_eval_token(client, diet="veg")
    headers = make_auth_header(token)

    empty = client.get("/api/cart", headers=headers)
    assert empty.status_code == 200
    assert empty.json()["item_count"] == 0
    assert empty.json()["pricing"]["total_amount"] == 0.0

    # Add D0001 (₹220 x 2 = ₹440)
    added = client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 2}, headers=headers)
    assert added.status_code == 200
    cart = added.json()
    assert cart["restaurant_id"] == "R001"
    assert cart["pricing"]["subtotal"] == 440.0
    assert cart["pricing"]["delivery_fee"] == 49.0
    assert cart["pricing"]["platform_fee"] == 5.0
    assert cart["pricing"]["taxes"] == 22.0
    assert cart["pricing"]["total_amount"] == 516.0

    item_id = cart["items"][0]["id"]

    # Update quantity to 3 (₹660 -> discounted delivery ₹29)
    updated = client.patch(f"/api/cart/items/{item_id}", json={"quantity": 3}, headers=headers)
    assert updated.status_code == 200
    u_cart = updated.json()
    assert u_cart["pricing"]["subtotal"] == 660.0
    assert u_cart["pricing"]["delivery_fee"] == 29.0
    assert u_cart["pricing"]["taxes"] == 33.0
    assert u_cart["pricing"]["total_amount"] == 727.0

    # Cross-restaurant dish conflict
    conflict = client.post("/api/cart/items", json={"dish_id": "D0009", "quantity": 1}, headers=headers)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "DIFFERENT_RESTAURANT_CONFLICT"

    # Remove item
    removed = client.delete(f"/api/cart/items/{item_id}", headers=headers)
    assert removed.status_code == 200
    assert removed.json()["item_count"] == 0
    assert removed.json()["restaurant_id"] is None


def test_confirmation_security_invalid_expired_reused_and_cart_change(
    client: TestClient, seeded_db: Session
) -> None:
    token_a = get_eval_token(client, diet="veg")
    token_b = get_eval_token(client, diet="veg")
    headers_a = make_auth_header(token_a)
    headers_b = make_auth_header(token_b)

    # 1. Invalid confirmation ID rejected
    bad = client.post("/api/orders", json={"confirmation_id": "CFM-FAKE123"}, headers=headers_a)
    assert bad.status_code == 400
    assert bad.json()["code"] == "INVALID_CONFIRMATION"

    # Add item and generate preview for user A
    client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers_a)
    preview_1 = client.post("/api/orders/preview", headers=headers_a).json()
    cfm_1 = preview_1["confirmation_id"]

    # 2. User B cannot use User A's confirmation ID
    hijack = client.post("/api/orders", json={"confirmation_id": cfm_1}, headers=headers_b)
    assert hijack.status_code == 403
    assert hijack.json()["code"] == "CONFIRMATION_USER_MISMATCH"

    # 3. Modifying cart invalidates previous confirmation ID
    client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=headers_a)
    stale = client.post("/api/orders", json={"confirmation_id": cfm_1}, headers=headers_a)
    assert stale.status_code == 400
    assert stale.json()["code"] == "CONFIRMATION_INVALIDATED"

    # 4. Expired confirmation ID rejected
    preview_2 = client.post("/api/orders/preview", headers=headers_a).json()
    cfm_2 = preview_2["confirmation_id"]
    cfm_row = seeded_db.scalar(select(OrderConfirmation).where(OrderConfirmation.id == cfm_2))
    cfm_row.expires_at = utc_now() - timedelta(minutes=1)
    seeded_db.commit()

    expired = client.post("/api/orders", json={"confirmation_id": cfm_2}, headers=headers_a)
    assert expired.status_code == 400
    assert expired.json()["code"] == "CONFIRMATION_EXPIRED"

    # 5. Valid confirmation places order and cannot be reused
    preview_3 = client.post("/api/orders/preview", headers=headers_a).json()
    cfm_3 = preview_3["confirmation_id"]

    placed = client.post("/api/orders", json={"confirmation_id": cfm_3}, headers=headers_a)
    assert placed.status_code == 201
    order = placed.json()
    assert order["status"] == "PLACED"
    assert len(order["items"]) == 2

    # Cart is cleared after placement
    assert client.get("/api/cart", headers=headers_a).json()["item_count"] == 0

    # Reuse rejected
    reused = client.post("/api/orders", json={"confirmation_id": cfm_3}, headers=headers_a)
    assert reused.status_code == 400
    assert reused.json()["code"] == "CONFIRMATION_ALREADY_USED"


def test_order_tracking_simulator_cancellation_and_isolation(
    client: TestClient, seeded_db: Session
) -> None:
    from app.services.owner_service import seed_demo_owners

    seed_demo_owners(seeded_db)
    token_a = get_eval_token(client, diet="veg")
    token_b = get_eval_token(client, diet="veg")
    headers_a = make_auth_header(token_a)
    headers_b = make_auth_header(token_b)

    owner_login = client.post(
        "/api/owner/auth/login",
        json={"email": "owner.r001@twiggygenie.demo", "password": "Owner@123"},
    )
    assert owner_login.status_code == 200
    owner_headers = make_auth_header(owner_login.json()["access_token"])

    # User A places order 1 (restaurant R001)
    client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}, headers=headers_a)
    cfm1 = client.post("/api/orders/preview", headers=headers_a).json()["confirmation_id"]
    order1 = client.post("/api/orders", json={"confirmation_id": cfm1}, headers=headers_a).json()
    assert order1["status"] == "PLACED"
    assert order1["confirmation_status"] == "PENDING_RESTAURANT_CONFIRMATION"

    # Cart & Order isolation: User B sees empty cart and cannot access User A's order
    assert client.get("/api/cart", headers=headers_b).json()["item_count"] == 0
    assert client.get("/api/orders", headers=headers_b).json() == []
    assert client.get(f"/api/orders/{order1['id']}", headers=headers_b).status_code == 404

    # Customers MUST NOT be allowed to accept or advance their own orders!
    self_accept = client.post(
        f"/api/orders/{order1['id']}/advance-status",
        headers=headers_a,
    )
    assert self_accept.status_code == 403
    assert self_accept.json()["code"] == "OWNER_AUTHORIZATION_REQUIRED"

    # Invalid skip transition rejected for the restaurant owner
    skip = client.post(
        f"/api/owner/orders/{order1['id']}/advance-status",
        json={"next_status": "DELIVERED"},
        headers=owner_headers,
    )
    assert skip.status_code == 400
    assert skip.json()["code"] == "INVALID_STATUS_TRANSITION"

    # Controlled lifecycle via authorized restaurant owner: PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    for expected in ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]:
        step = client.post(
            f"/api/owner/orders/{order1['id']}/advance-status",
            headers=owner_headers,
        )
        assert step.status_code == 200
        assert step.json()["status"] == expected

    # Cannot cancel delivered order
    assert (
        client.post(f"/api/orders/{order1['id']}/cancel", headers=headers_a).status_code == 400
    )

    # User A places order 2 and cancels while PLACED
    client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=headers_a)
    cfm2 = client.post("/api/orders/preview", headers=headers_a).json()["confirmation_id"]
    order2 = client.post("/api/orders", json={"confirmation_id": cfm2}, headers=headers_a).json()

    cancelled = client.post(
        f"/api/orders/{order2['id']}/cancel",
        json={"reason": "Changed mind"},
        headers=headers_a,
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"
    assert cancelled.json()["cancellation_reason"] == "Changed mind"
