"""HTTP clients used by order-service to talk to the other microservices.

Kept in a separate module so unit tests can replace these functions with
fakes (no network needed).
"""
import os

import requests

USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://localhost:5001")
PRODUCT_SERVICE_URL = os.getenv("PRODUCT_SERVICE_URL", "http://localhost:5002")
TIMEOUT = float(os.getenv("UPSTREAM_TIMEOUT", "5"))


class UpstreamError(Exception):
    """Raised when a dependent service is unreachable or misbehaving."""


def _call(method, url, **kwargs):
    try:
        return requests.request(method, url, timeout=TIMEOUT, **kwargs)
    except requests.RequestException as exc:
        raise UpstreamError(f"{method} {url} failed: {exc}") from exc


def get_user(user_id):
    """Return the user dict, or None if it doesn't exist."""
    resp = _call("GET", f"{USER_SERVICE_URL}/users/{user_id}")
    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        raise UpstreamError(f"user-service returned {resp.status_code}")
    return resp.json()


def get_product(product_id):
    """Return the product dict, or None if it doesn't exist."""
    resp = _call("GET", f"{PRODUCT_SERVICE_URL}/products/{product_id}")
    if resp.status_code == 404:
        return None
    if resp.status_code != 200:
        raise UpstreamError(f"product-service returned {resp.status_code}")
    return resp.json()


def reserve_stock(product_id, quantity):
    """Return (ok, payload). ok=False means not enough stock."""
    resp = _call("POST", f"{PRODUCT_SERVICE_URL}/products/{product_id}/reserve",
                 json={"quantity": quantity})
    if resp.status_code == 200:
        return True, resp.json()
    if resp.status_code in (404, 409):
        return False, resp.json()
    raise UpstreamError(f"product-service returned {resp.status_code}")


def release_stock(product_id, quantity):
    _call("POST", f"{PRODUCT_SERVICE_URL}/products/{product_id}/release",
          json={"quantity": quantity})
