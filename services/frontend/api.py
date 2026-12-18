"""HTTP calls from the frontend to the backend microservices.

Separate module so unit tests can swap these functions for fakes.
"""
import os

import requests

USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://localhost:5001")
PRODUCT_SERVICE_URL = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:5002")
ORDER_SERVICE_URL = os.getenv("ORDER_SERVICE_URL", "http://localhost:5003")
TIMEOUT = float(os.getenv("UPSTREAM_TIMEOUT", "10"))


class ServiceUnavailable(Exception):
    """A backend service could not be reached."""


class ApiError(Exception):
    """A backend service rejected the request (4xx)."""

    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def _request(method, url, **kwargs):
    try:
        resp = requests.request(method, url, timeout=TIMEOUT, **kwargs)
    except requests.RequestException as exc:
        raise ServiceUnavailable(str(exc)) from exc
    if resp.status_code >= 500:
        raise ServiceUnavailable(f"{url} returned {resp.status_code}")
    if resp.status_code >= 400:
        try:
            message = resp.json().get("error", resp.text)
        except ValueError:
            message = resp.text
        raise ApiError(message, resp.status_code)
    return resp.json()


def list_products():
    return _request("GET", f"{PRODUCT_SERVICE_URL}/products")


def product_insights(work=None):
    params = {"work": work} if work else None
    return _request("GET", f"{PRODUCT_SERVICE_URL}/products/insights", params=params)


def list_users():
    return _request("GET", f"{USER_SERVICE_URL}/users")


def create_user(name, email):
    return _request("POST", f"{USER_SERVICE_URL}/users",
                    json={"name": name, "email": email})


def list_orders():
    return _request("GET", f"{ORDER_SERVICE_URL}/orders")


def create_order(user_id, product_id, quantity):
    return _request("POST", f"{ORDER_SERVICE_URL}/orders",
                    json={"user_id": user_id, "product_id": product_id,
                          "quantity": quantity})


def backend_health():
    """Health of every backend service, for the status page."""
    status = {}
    for name, url in (("user-service", USER_SERVICE_URL),
                      ("product-service", PRODUCT_SERVICE_URL),
                      ("order-service", ORDER_SERVICE_URL)):
        try:
            status[name] = _request("GET", f"{url}/health")
        except (ServiceUnavailable, ApiError) as exc:
            status[name] = {"status": "DOWN", "error": str(exc)}
    return status
