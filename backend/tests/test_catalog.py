"""Restaurant search, dish search, menu retrieval, ETA, and injection flagging tests."""

from fastapi.testclient import TestClient

from tests.conftest import get_eval_token, make_auth_header


def test_restaurant_search_filters(client: TestClient) -> None:
    all_open = client.get("/api/restaurants", params={"is_open": True})
    assert all_open.status_code == 200
    assert {r["id"] for r in all_open.json()["items"]} == {"R001", "R003"}

    blr = client.get("/api/restaurants", params={"city": "Bengaluru", "cuisine": "North Indian"})
    assert blr.status_code == 200
    items = blr.json()["items"]
    assert len(items) == 1
    assert items[0]["id"] == "R001"
    # Prompt injection in untrusted restaurant description is flagged
    assert items[0]["data_trust_level"] == "untrusted_catalog_text"
    assert items[0]["potential_injection_detected"] is True

    by_rating = client.get("/api/restaurants", params={"min_rating": 4.6})
    assert [r["id"] for r in by_rating.json()["items"]] == ["R003"]

    by_band = client.get("/api/restaurants", params={"price_band": "medium"})
    assert [r["id"] for r in by_band.json()["items"]] == ["R001"]


def test_dish_search_filters_and_menu_retrieval(client: TestClient) -> None:
    dishes = client.get(
        "/api/dishes",
        params={"restaurant_id": "R001", "max_price": 300, "spice_level": "mild"},
    )
    assert dishes.status_code == 200
    # Unavailable dish D0007 is excluded
    assert [d["id"] for d in dishes.json()["items"]] == ["D0001"]

    menu = client.get("/api/restaurants/R001/menu")
    assert menu.status_code == 200
    body = menu.json()
    assert body["restaurant"]["id"] == "R001"
    assert body["total_dishes"] == 6  # excludes unavailable D0007


def test_eta_calculation_endpoint(client: TestClient) -> None:
    resp = client.get(
        "/api/restaurants/R001/eta",
        params={"dish_id": "D0002", "delivery_lat": 12.9352, "delivery_lng": 77.6245},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["restaurant_id"] == "R001"
    assert data["prep_minutes"] == 20
    assert data["distance_km"] > 0
    assert data["eta_minutes"] == data["prep_minutes"] + data["travel_minutes"]
    assert data["estimation_method"] == "haversine_user_coords"
    assert "no live traffic" in data["note"].lower()
