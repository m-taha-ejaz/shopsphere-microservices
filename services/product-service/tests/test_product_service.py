import pytest

from app import SEED_PRODUCTS, create_app, db


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://",
                      "INSIGHT_WORK": 100})
    with app.test_client() as client:
        yield client
    with app.app_context():
        db.drop_all()


def test_health_reports_up(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["service"] == "product-service"


def test_catalogue_is_seeded(client):
    products = client.get("/products").get_json()
    assert len(products) == len(SEED_PRODUCTS)
    assert products[0]["name"] == "Wireless Mouse"


def test_get_product_and_404(client):
    assert client.get("/products/1").get_json()["id"] == 1
    assert client.get("/products/999").status_code == 404


def test_create_product(client):
    resp = client.post("/products", json={"name": "Webcam", "price": 45.5, "stock": 10})
    assert resp.status_code == 201
    assert resp.get_json()["price"] == 45.5


@pytest.mark.parametrize("payload", [
    {"name": "", "price": 10, "stock": 1},
    {"name": "Free", "price": 0, "stock": 1},
    {"name": "Neg", "price": 5, "stock": -1},
    {"name": "Text", "price": "abc", "stock": 1},
])
def test_create_product_validation(client, payload):
    assert client.post("/products", json=payload).status_code == 400


def test_duplicate_product_name_returns_409(client):
    resp = client.post("/products", json={"name": "Wireless Mouse", "price": 1, "stock": 1})
    assert resp.status_code == 409


def test_reserve_decrements_stock(client):
    before = client.get("/products/1").get_json()["stock"]
    resp = client.post("/products/1/reserve", json={"quantity": 3})
    assert resp.status_code == 200
    assert resp.get_json()["stock"] == before - 3


def test_reserve_more_than_available_returns_409(client):
    resp = client.post("/products/3/reserve", json={"quantity": 10_000})
    assert resp.status_code == 409
    assert resp.get_json()["error"] == "Insufficient stock"


@pytest.mark.parametrize("qty", [0, -2, "x", None])
def test_reserve_rejects_bad_quantity(client, qty):
    assert client.post("/products/1/reserve", json={"quantity": qty}).status_code == 400


def test_reserve_unknown_product_returns_404(client):
    assert client.post("/products/999/reserve", json={"quantity": 1}).status_code == 404


def test_release_restores_stock(client):
    before = client.get("/products/2").get_json()["stock"]
    client.post("/products/2/reserve", json={"quantity": 5})
    resp = client.post("/products/2/release", json={"quantity": 5})
    assert resp.get_json()["stock"] == before


def test_insights_returns_score_per_product(client):
    resp = client.get("/products/insights?work=50")
    assert resp.status_code == 200
    body = resp.get_json()
    assert len(body["insights"]) == len(SEED_PRODUCTS)
    assert all(0 <= i["demand_score"] < 100 for i in body["insights"])
    assert body["work"] == 50


def test_insights_is_deterministic(client):
    first = client.get("/products/insights?work=50").get_json()["insights"]
    second = client.get("/products/insights?work=50").get_json()["insights"]
    assert first == second


def test_insights_rejects_non_integer_work(client):
    assert client.get("/products/insights?work=abc").status_code == 400


def test_metrics_endpoint(client):
    client.post("/products/1/reserve", json={"quantity": 2})
    text = client.get("/metrics").get_data(as_text=True)
    assert "stock_reserved_units_total 2.0" in text
