"""The REST routes the web app uses: same service, session-cookie auth."""

from fastapi.testclient import TestClient

from main import app
from tests.helpers import find_dish


def test_commerce_routes_need_login():
    c = TestClient(app)
    for method, path in [("get", "/api/restaurants"), ("get", "/api/cart"), ("post", "/api/orders/preview"),
                         ("get", "/api/orders"), ("get", "/api/restaurants/R001/menu")]:
        assert getattr(c, method)(path).status_code == 401, path


def test_search_and_menu(make_user):
    c, _ = make_user(city="Bengaluru")
    results = c.get("/api/restaurants", params={"max_price": 250, "veg_only": True}).json()
    assert results and all(r["city"] == "Bengaluru" for r in results)
    menu = c.get(f"/api/restaurants/{results[0]['id']}/menu", params={"max_price": 250}).json()
    assert menu["dishes"] and all(d["price"] <= 250 for d in menu["dishes"])


def test_refusal_comes_back_as_structured_json(make_user):
    c, _ = make_user()
    c.post("/profile", data={"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"]})
    dish = find_dish(has_allergen="peanut")
    r = c.post("/api/cart/items", json={"dish_id": dish.id})
    assert r.status_code == 422
    assert r.json()["error"] == "ALLERGEN_CONFLICT" and r.json()["allergen"] == "peanut"


def test_order_flow_over_rest(make_user):
    c, _ = make_user()
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    assert c.post("/api/cart/items", json={"dish_id": dish.id, "quantity": 1}).status_code == 200
    assert c.patch(f"/api/cart/items/{dish.id}", json={"quantity": 2}).json()["lines"][0]["qty"] == 2

    preview = c.post("/api/orders/preview").json()
    assert preview["total"] == 2 * dish.price
    r = c.post("/api/orders", json={"confirmation_id": "not-a-real-id"})
    assert r.status_code == 409 and r.json()["error"] == "CONFIRMATION_INVALID"

    order = c.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]}).json()
    assert order["status"] == "PLACED"
    assert c.get(f"/api/orders/{order['order_id']}").json()["order_id"] == order["order_id"]
    assert [o["order_id"] for o in c.get("/api/orders").json()] == [order["order_id"]]
    assert c.post(f"/api/orders/{order['order_id']}/cancel", json={"reason": "test"}).json()["status"] == "CANCELLED"


def test_other_users_order_is_404(make_user):
    a, _ = make_user()
    b, _ = make_user()
    dish = find_dish(restaurant_id="R001", veg_type="veg", no_allergens=True)
    a.post("/api/cart/items", json={"dish_id": dish.id})
    preview = a.post("/api/orders/preview").json()
    order = a.post("/api/orders", json={"confirmation_id": preview["confirmation_id"]}).json()
    assert b.get(f"/api/orders/{order['order_id']}").status_code == 404
    assert b.post(f"/api/orders/{order['order_id']}/cancel").status_code == 404
