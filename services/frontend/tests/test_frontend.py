"""Unit tests for the frontend. Backend calls are replaced with fakes."""
import pytest

import api
from app import create_app

PRODUCTS = [{"id": 1, "name": "Wireless Mouse", "price": 19.99, "stock": 120}]
USERS = [{"id": 1, "name": "Ali Khan", "email": "ali@x.com"}]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "list_products", lambda: PRODUCTS)
    monkeypatch.setattr(api, "list_users", lambda: USERS)
    monkeypatch.setattr(api, "list_orders", lambda: [])
    app = create_app({"TESTING": True, "APP_VERSION": "v9.9.9"})
    with app.test_client() as client:
        yield client


def test_health(client):
    assert client.get("/health").get_json()["service"] == "frontend"


def test_home_page_lists_products(client):
    html = client.get("/").get_data(as_text=True)
    assert "Wireless Mouse" in html
    assert "$19.99" in html


def test_footer_shows_version_and_student(client):
    html = client.get("/").get_data(as_text=True)
    assert "v9.9.9" in html
    assert "FA23-BCT-028" in html


def test_users_page(client):
    html = client.get("/users").get_data(as_text=True)
    assert "ali@x.com" in html
    assert 'id="register-form"' in html


def test_register_user_success_flash(client, monkeypatch):
    monkeypatch.setattr(api, "create_user", lambda n, e: {"id": 7, "name": n, "email": e})
    resp = client.post("/users", data={"name": "Sara", "email": "s@x.com"},
                       follow_redirects=True)
    assert "User &#39;Sara&#39; registered with ID 7" in resp.get_data(as_text=True)


def test_register_user_error_flash(client, monkeypatch):
    def reject(_n, _e):
        raise api.ApiError("A user with this email already exists", 409)
    monkeypatch.setattr(api, "create_user", reject)
    resp = client.post("/users", data={"name": "Sara", "email": "s@x.com"},
                       follow_redirects=True)
    assert "Registration failed" in resp.get_data(as_text=True)


def test_place_order_success_flash(client, monkeypatch):
    monkeypatch.setattr(api, "create_order", lambda u, p, q: {
        "id": 3, "quantity": q, "product_name": "Wireless Mouse",
        "user_name": "Ali Khan", "total_price": 39.98})
    resp = client.post("/orders", data={"user_id": "1", "product_id": "1", "quantity": "2"},
                       follow_redirects=True)
    assert "Order #3 confirmed" in resp.get_data(as_text=True)


def test_place_order_with_missing_fields(client):
    resp = client.post("/orders", data={"user_id": "", "product_id": "1"},
                       follow_redirects=True)
    assert "Order failed" in resp.get_data(as_text=True)


def test_backend_down_shows_503_page(client, monkeypatch):
    def down():
        raise api.ServiceUnavailable("product-service unreachable")
    monkeypatch.setattr(api, "list_products", down)
    resp = client.get("/")
    assert resp.status_code == 503
    assert "temporarily unavailable" in resp.get_data(as_text=True)


def test_insights_page(client, monkeypatch):
    monkeypatch.setattr(api, "product_insights", lambda work=None: {
        "insights": [{"product_id": 1, "name": "Wireless Mouse", "demand_score": 42}],
        "work": 100, "elapsed_ms": 1.5, "pod": "product-abc"})
    html = client.get("/insights").get_data(as_text=True)
    assert "product-abc" in html and "42" in html


def test_status_page(client, monkeypatch):
    monkeypatch.setattr(api, "backend_health", lambda: {
        "user-service": {"status": "UP", "version": "v1", "pod": "u-1"},
        "order-service": {"status": "DOWN", "error": "timeout"}})
    html = client.get("/status").get_data(as_text=True)
    assert "user-service" in html and "DOWN" in html
