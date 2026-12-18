"""Unit tests for the frontend's backend-API layer (requests is faked)."""
import pytest
import requests

import api


class FakeResponse:
    def __init__(self, status_code, payload=None, text="", bad_json=False):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self._bad_json = bad_json

    def json(self):
        if self._bad_json:
            raise ValueError("not json")
        return self._payload


@pytest.fixture
def fake_http(monkeypatch):
    state = {"responses": [], "calls": []}

    def fake_request(method, url, timeout=None, **kwargs):
        state["calls"].append((method, url, kwargs))
        result = state["responses"].pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(api.requests, "request", fake_request)
    return state


def test_list_products(fake_http):
    fake_http["responses"].append(FakeResponse(200, [{"id": 1}]))
    assert api.list_products() == [{"id": 1}]
    assert fake_http["calls"][0][1].endswith("/products")


def test_client_error_raises_api_error_with_message(fake_http):
    fake_http["responses"].append(FakeResponse(409, {"error": "already exists"}))
    with pytest.raises(api.ApiError) as exc:
        api.create_user("A", "a@x.com")
    assert exc.value.status == 409 and "already exists" in str(exc.value)


def test_client_error_without_json_body(fake_http):
    fake_http["responses"].append(FakeResponse(400, text="Bad Request", bad_json=True))
    with pytest.raises(api.ApiError) as exc:
        api.list_users()
    assert "Bad Request" in str(exc.value)


def test_server_error_raises_service_unavailable(fake_http):
    fake_http["responses"].append(FakeResponse(502))
    with pytest.raises(api.ServiceUnavailable):
        api.list_orders()


def test_connection_error_raises_service_unavailable(fake_http):
    fake_http["responses"].append(requests.Timeout("timed out"))
    with pytest.raises(api.ServiceUnavailable):
        api.list_products()


def test_create_order_sends_json(fake_http):
    fake_http["responses"].append(FakeResponse(201, {"id": 1}))
    api.create_order(1, 2, 3)
    method, url, kwargs = fake_http["calls"][0]
    assert method == "POST" and url.endswith("/orders")
    assert kwargs["json"] == {"user_id": 1, "product_id": 2, "quantity": 3}


def test_product_insights_passes_work_param(fake_http):
    fake_http["responses"] += [FakeResponse(200, {}), FakeResponse(200, {})]
    api.product_insights(500)
    api.product_insights()
    assert fake_http["calls"][0][2]["params"] == {"work": 500}
    assert fake_http["calls"][1][2]["params"] is None


def test_backend_health_reports_down_services(fake_http):
    fake_http["responses"] += [
        FakeResponse(200, {"status": "UP"}),
        requests.ConnectionError("refused"),
        FakeResponse(200, {"status": "UP"}),
    ]
    health = api.backend_health()
    assert health["user-service"]["status"] == "UP"
    assert health["product-service"]["status"] == "DOWN"
    assert health["order-service"]["status"] == "UP"
