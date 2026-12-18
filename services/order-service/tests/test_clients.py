"""Unit tests for the HTTP client layer (requests is faked, no network)."""
import pytest
import requests

import clients


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


@pytest.fixture
def fake_http(monkeypatch):
    """Queue up responses; records every call made."""
    state = {"responses": [], "calls": []}

    def fake_request(method, url, timeout=None, **kwargs):
        state["calls"].append((method, url, kwargs.get("json")))
        result = state["responses"].pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(clients.requests, "request", fake_request)
    return state


def test_get_user_found(fake_http):
    fake_http["responses"].append(FakeResponse(200, {"id": 1, "name": "Ali"}))
    assert clients.get_user(1)["name"] == "Ali"
    assert fake_http["calls"][0][1].endswith("/users/1")


def test_get_user_not_found_returns_none(fake_http):
    fake_http["responses"].append(FakeResponse(404))
    assert clients.get_user(9) is None


def test_get_user_server_error_raises(fake_http):
    fake_http["responses"].append(FakeResponse(500))
    with pytest.raises(clients.UpstreamError):
        clients.get_user(1)


def test_network_failure_raises_upstream_error(fake_http):
    fake_http["responses"].append(requests.ConnectionError("refused"))
    with pytest.raises(clients.UpstreamError):
        clients.get_product(1)


def test_get_product_variants(fake_http):
    fake_http["responses"] += [FakeResponse(200, {"id": 2}), FakeResponse(404), FakeResponse(503)]
    assert clients.get_product(2) == {"id": 2}
    assert clients.get_product(3) is None
    with pytest.raises(clients.UpstreamError):
        clients.get_product(4)


def test_reserve_stock_outcomes(fake_http):
    fake_http["responses"] += [
        FakeResponse(200, {"stock": 4}),
        FakeResponse(409, {"error": "Insufficient stock"}),
        FakeResponse(500),
    ]
    assert clients.reserve_stock(1, 2) == (True, {"stock": 4})
    assert clients.reserve_stock(1, 99) == (False, {"error": "Insufficient stock"})
    with pytest.raises(clients.UpstreamError):
        clients.reserve_stock(1, 1)
    assert fake_http["calls"][0][2] == {"quantity": 2}


def test_release_stock_posts_quantity(fake_http):
    fake_http["responses"].append(FakeResponse(200, {}))
    clients.release_stock(5, 3)
    method, url, body = fake_http["calls"][0]
    assert method == "POST" and url.endswith("/products/5/release") and body == {"quantity": 3}
