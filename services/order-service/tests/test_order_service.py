"""Unit tests for order-service.

user-service and product-service are replaced with in-memory fakes, so these
tests check order-service's own logic without any network calls.
"""
import pytest

import clients
from app import create_app, db

USERS = {1: {"id": 1, "name": "Ali Khan", "email": "ali@x.com"}}


class FakeCatalogue:
    def __init__(self):
        self.products = {
            10: {"id": 10, "name": "Keyboard", "price": 79.5, "stock": 5},
        }
        self.released = []

    def get_product(self, product_id):
        return self.products.get(product_id)

    def reserve_stock(self, product_id, quantity):
        product = self.products.get(product_id)
        if product is None:
            return False, {"error": "Product not found"}
        if product["stock"] < quantity:
            return False, {"error": "Insufficient stock", "available": product["stock"]}
        product["stock"] -= quantity
        return True, product

    def release_stock(self, product_id, quantity):
        self.released.append((product_id, quantity))
        self.products[product_id]["stock"] += quantity


@pytest.fixture
def catalogue(monkeypatch):
    fake = FakeCatalogue()
    monkeypatch.setattr(clients, "get_user", lambda uid: USERS.get(uid))
    monkeypatch.setattr(clients, "get_product", fake.get_product)
    monkeypatch.setattr(clients, "reserve_stock", fake.reserve_stock)
    monkeypatch.setattr(clients, "release_stock", fake.release_stock)
    return fake


@pytest.fixture
def app():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://"})
    yield app
    with app.app_context():
        db.drop_all()


@pytest.fixture
def client(app, catalogue):
    with app.test_client() as client:
        yield client


def test_health_reports_up(client):
    assert client.get("/health").get_json()["service"] == "order-service"


def test_place_order_success(client, catalogue):
    resp = client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 2})
    assert resp.status_code == 201
    order = resp.get_json()
    assert order["user_name"] == "Ali Khan"
    assert order["product_name"] == "Keyboard"
    assert order["total_price"] == 159.0
    assert order["status"] == "CONFIRMED"
    assert catalogue.products[10]["stock"] == 3


def test_orders_are_listed_newest_first(client):
    client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 1})
    client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 1})
    ids = [o["id"] for o in client.get("/orders").get_json()]
    assert ids == [2, 1]


def test_get_order_by_id_and_404(client):
    client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 1})
    assert client.get("/orders/1").status_code == 200
    assert client.get("/orders/42").status_code == 404


def test_unknown_user_is_rejected(client):
    resp = client.post("/orders", json={"user_id": 99, "product_id": 10, "quantity": 1})
    assert resp.status_code == 404
    assert "User 99" in resp.get_json()["error"]


def test_unknown_product_is_rejected(client):
    resp = client.post("/orders", json={"user_id": 1, "product_id": 77, "quantity": 1})
    assert resp.status_code == 404


def test_insufficient_stock_returns_409(client, catalogue):
    resp = client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 50})
    assert resp.status_code == 409
    assert resp.get_json()["available"] == 5
    assert catalogue.products[10]["stock"] == 5  # nothing was taken


@pytest.mark.parametrize("payload", [
    {},
    {"user_id": "a", "product_id": 10},
    {"user_id": 1, "product_id": 10, "quantity": 0},
])
def test_invalid_payload_returns_400(client, payload):
    assert client.post("/orders", json=payload).status_code == 400


def test_dependency_down_returns_503(client, monkeypatch):
    def unavailable(_uid):
        raise clients.UpstreamError("user-service unreachable")
    monkeypatch.setattr(clients, "get_user", unavailable)
    resp = client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 1})
    assert resp.status_code == 503


def test_stock_is_released_if_order_cannot_be_saved(client, catalogue, monkeypatch, app):
    def broken_commit():
        raise RuntimeError("database write failed")
    with app.app_context():
        monkeypatch.setattr(db.session, "commit", broken_commit)
        resp = client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 2})
    assert resp.status_code == 500
    assert catalogue.released == [(10, 2)]
    assert catalogue.products[10]["stock"] == 5


def test_metrics_count_order_outcomes(client):
    client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 1})
    client.post("/orders", json={"user_id": 1, "product_id": 10, "quantity": 99})
    text = client.get("/metrics").get_data(as_text=True)
    assert 'orders_created_total{outcome="confirmed"} 1.0' in text
    assert 'orders_created_total{outcome="rejected"} 1.0' in text
