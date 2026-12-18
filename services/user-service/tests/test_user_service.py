import pytest

from app import create_app, db


@pytest.fixture
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://"})
    with app.test_client() as client:
        yield client
    with app.app_context():
        db.drop_all()


def test_health_reports_up(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "UP"
    assert resp.get_json()["service"] == "user-service"


def test_ready_checks_database(client):
    assert client.get("/ready").status_code == 200


def test_create_user_returns_201(client):
    resp = client.post("/users", json={"name": "Ali Khan", "email": "Ali@Example.com"})
    assert resp.status_code == 201
    body = resp.get_json()
    assert body["id"] == 999
    assert body["email"] == "ali@example.com"  # normalised to lower case


def test_list_users(client):
    client.post("/users", json={"name": "A", "email": "a@x.com"})
    client.post("/users", json={"name": "B", "email": "b@x.com"})
    resp = client.get("/users")
    assert resp.status_code == 200
    assert [u["name"] for u in resp.get_json()] == ["A", "B"]


def test_get_user_by_id(client):
    client.post("/users", json={"name": "Sara", "email": "sara@x.com"})
    resp = client.get("/users/1")
    assert resp.status_code == 200
    assert resp.get_json()["name"] == "Sara"


def test_get_unknown_user_returns_404(client):
    assert client.get("/users/999").status_code == 404


def test_duplicate_email_returns_409(client):
    client.post("/users", json={"name": "A", "email": "dup@x.com"})
    resp = client.post("/users", json={"name": "B", "email": "DUP@x.com"})
    assert resp.status_code == 409


@pytest.mark.parametrize("payload", [
    {},
    {"name": "No Email"},
    {"email": "noname@x.com"},
    {"name": "Bad", "email": "not-an-email"},
])
def test_invalid_payload_returns_400(client, payload):
    assert client.post("/users", json=payload).status_code == 400


def test_metrics_endpoint_exposes_prometheus_data(client):
    client.post("/users", json={"name": "M", "email": "m@x.com"})
    resp = client.get("/metrics")
    assert resp.status_code == 200
    text = resp.get_data(as_text=True)
    assert "flask_http_request_total" in text
    assert "users_created_total 1.0" in text
