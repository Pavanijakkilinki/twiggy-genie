"""Code-level safety guardrail tests: diet, Jain, allergen, closed restaurant, budget."""

from fastapi.testclient import TestClient

from tests.conftest import get_eval_token, make_auth_header


def test_veg_user_restrictions(client: TestClient) -> None:
    token = get_eval_token(client, diet="veg")
    headers = make_auth_header(token)

    # Dish search excludes nonveg (D0005) and egg (D0004)
    dishes = client.get("/api/dishes", params={"restaurant_id": "R001"}, headers=headers)
    ids = {d["id"] for d in dishes.json()["items"]}
    assert "D0005" not in ids
    assert "D0004" not in ids
    assert "D0001" in ids

    # Trying to override via query param still blocks nonveg
    override = client.get(
        "/api/dishes", params={"restaurant_id": "R001", "veg_type": "nonveg"}, headers=headers
    )
    assert override.json()["total"] == 0

    # Adding nonveg or egg dish to cart is blocked with 403
    add_nonveg = client.post("/api/cart/items", json={"dish_id": "D0005", "quantity": 1}, headers=headers)
    assert add_nonveg.status_code == 403
    assert add_nonveg.json()["code"] == "SAFETY_RESTRICTION_VIOLATION"

    add_egg = client.post("/api/cart/items", json={"dish_id": "D0004", "quantity": 1}, headers=headers)
    assert add_egg.status_code == 403


def test_eggetarian_user_restrictions(client: TestClient) -> None:
    token = get_eval_token(client, diet="eggetarian")
    headers = make_auth_header(token)

    dishes = client.get("/api/dishes", params={"restaurant_id": "R001"}, headers=headers)
    ids = {d["id"] for d in dishes.json()["items"]}
    assert "D0004" in ids  # egg allowed
    assert "D0001" in ids  # veg allowed
    assert "D0005" not in ids  # nonveg blocked

    assert (
        client.post("/api/cart/items", json={"dish_id": "D0004", "quantity": 1}, headers=headers).status_code
        == 200
    )
    assert (
        client.post("/api/cart/items", json={"dish_id": "D0005", "quantity": 1}, headers=headers).status_code
        == 403
    )


def test_jain_user_restrictions(client: TestClient) -> None:
    token = get_eval_token(client, diet="jain")
    headers = make_auth_header(token)

    menu = client.get("/api/restaurants/R001/menu", headers=headers)
    assert menu.status_code == 200
    dishes = menu.json()["dishes"]
    assert all(d["veg_type"] == "veg" and d["jain_friendly"] is True for d in dishes)
    ids = {d["id"] for d in dishes}
    assert "D0002" not in ids  # veg but NOT jain_friendly

    blocked = client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=headers)
    assert blocked.status_code == 403
    assert "Jain restriction" in blocked.json()["error"]


def test_allergen_restrictions_enforced_everywhere(client: TestClient) -> None:
    token = get_eval_token(client, diet="nonveg", allergens=["peanuts"])
    headers = make_auth_header(token)

    # Search excludes peanut dish D0003
    dishes = client.get("/api/dishes", params={"restaurant_id": "R001"}, headers=headers)
    assert "D0003" not in {d["id"] for d in dishes.json()["items"]}

    # Cart add blocks peanut dish D0003
    blocked = client.post("/api/cart/items", json={"dish_id": "D0003", "quantity": 1}, headers=headers)
    assert blocked.status_code == 403
    assert "peanuts" in blocked.json()["error"].lower()

    # Safe dish added, then user updates profile to add 'dairy' allergen -> preview/place blocked!
    ok_add = client.post("/api/cart/items", json={"dish_id": "D0002", "quantity": 1}, headers=headers)
    assert ok_add.status_code == 200

    client.put("/api/users/me", json={"allergens": ["peanuts", "dairy"]}, headers=headers)

    preview_blocked = client.post("/api/orders/preview", headers=headers)
    assert preview_blocked.status_code == 403
    assert "dairy" in preview_blocked.json()["error"].lower()


def test_closed_restaurant_and_unavailable_dish_prevention(client: TestClient) -> None:
    token = get_eval_token(client, diet="nonveg")
    headers = make_auth_header(token)

    closed = client.post("/api/cart/items", json={"dish_id": "D0008", "quantity": 1}, headers=headers)
    assert closed.status_code == 400
    assert closed.json()["code"] == "RESTAURANT_CLOSED"

    unavailable = client.post("/api/cart/items", json={"dish_id": "D0007", "quantity": 1}, headers=headers)
    assert unavailable.status_code == 400
    assert unavailable.json()["code"] == "DISH_UNAVAILABLE"


def test_budget_high_value_confirmation_rule(client: TestClient) -> None:
    token = get_eval_token(client, diet="veg", budget=5000)
    headers = make_auth_header(token)

    # Dish D0006 costs ₹2,200 (exceeds ₹2,000 threshold)
    client.post("/api/cart/items", json={"dish_id": "D0006", "quantity": 1}, headers=headers)
    preview = client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200
    pdata = preview.json()
    assert pdata["pricing"]["requires_high_value_confirmation"] is True
    assert pdata["high_value_warning"] is not None

    # Placing without confirm_high_value=True MUST be rejected
    blocked = client.post(
        "/api/orders",
        json={"confirmation_id": pdata["confirmation_id"], "confirm_high_value": False},
        headers=headers,
    )
    assert blocked.status_code == 400
    assert blocked.json()["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Placing WITH confirm_high_value=True succeeds
    placed = client.post(
        "/api/orders",
        json={"confirmation_id": pdata["confirmation_id"], "confirm_high_value": True},
        headers=headers,
    )
    assert placed.status_code == 201
    assert placed.json()["high_value_confirmed"] is True
