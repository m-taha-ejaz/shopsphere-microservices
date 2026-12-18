"""End-to-end functional tests for ShopSphere using Selenium WebDriver.

These drive a real browser against the running application, so every test
exercises the frontend AND the backend microservices AND PostgreSQL.
"""
import os
import uuid

import pytest
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait

STUDENT_REG = "FA23-BCT-028"


def wait_for(driver, locator, timeout=15):
    return WebDriverWait(driver, timeout).until(EC.visibility_of_element_located(locator))


def page_title(driver):
    return wait_for(driver, (By.ID, "page-title")).text


def flash_text(driver):
    return wait_for(driver, (By.ID, "flash-message")).text


def register_user(driver, base_url, name=None, email=None):
    name = name or f"Selenium User {uuid.uuid4().hex[:6]}"
    email = email or f"selenium.{uuid.uuid4().hex[:10]}@test.com"
    driver.get(f"{base_url}/users")
    wait_for(driver, (By.ID, "name")).send_keys(name)
    driver.find_element(By.ID, "email").send_keys(email)
    button = driver.find_element(By.ID, "register-btn")
    button.click()
    # Wait until the POST -> redirect has fully completed: the old page must be
    # gone and the result message visible. Without this, the next driver.get()
    # can race with the redirect (a real bug found during the first test run).
    WebDriverWait(driver, 15).until(EC.staleness_of(button))
    wait_for(driver, (By.ID, "flash-message"))
    return name, email


def stock_of(driver, base_url, product_id):
    driver.get(base_url + "/")
    return int(wait_for(driver, (By.ID, f"stock-{product_id}")).text)


# --------------------------------------------------------------------------- #
def test_home_page_shows_product_catalogue(driver, base_url):
    driver.get(base_url + "/")
    assert "ShopSphere" in driver.title
    assert page_title(driver) == "Product Catalogue"
    cards = driver.find_elements(By.CSS_SELECTOR, ".product-card")
    assert len(cards) >= 1, "product-service returned no products"
    assert STUDENT_REG in driver.find_element(By.ID, "student-info").text


@pytest.mark.parametrize("nav_id, expected_title", [
    ("nav-users", "Users"),
    ("nav-orders", "Orders"),
    ("nav-insights", "Demand Insights"),
    ("nav-status", "Service Status"),
    ("nav-products", "Product Catalogue"),
])
def test_navigation_menu(driver, base_url, nav_id, expected_title):
    driver.get(base_url + "/")
    wait_for(driver, (By.ID, nav_id)).click()
    assert page_title(driver) == expected_title


def test_register_new_user(driver, base_url):
    name, email = register_user(driver, base_url)
    assert f"User '{name}' registered" in flash_text(driver)
    emails = [td.text for td in driver.find_elements(By.CSS_SELECTOR, "#users-table .user-email")]
    assert email in emails


def test_duplicate_email_is_rejected(driver, base_url):
    _, email = register_user(driver, base_url)
    register_user(driver, base_url, name="Someone Else", email=email)
    assert "Registration failed" in flash_text(driver)
    assert "already exists" in flash_text(driver)


def test_place_order_end_to_end(driver, base_url):
    """User -> order -> stock reservation: touches all three backend services."""
    name, email = register_user(driver, base_url)
    stock_before = stock_of(driver, base_url, 1)

    driver.get(f"{base_url}/orders")
    Select(wait_for(driver, (By.ID, "user_id"))).select_by_visible_text(f"{name} ({email})")
    Select(driver.find_element(By.ID, "product_id")).select_by_value("1")
    qty = driver.find_element(By.ID, "quantity")
    qty.clear()
    qty.send_keys("2")
    driver.find_element(By.ID, "order-btn").click()

    message = flash_text(driver)
    assert "confirmed" in message and name in message
    first_row = driver.find_element(By.CSS_SELECTOR, "#orders-table .order-row")
    assert name in first_row.text and "CONFIRMED" in first_row.text

    assert stock_of(driver, base_url, 1) == stock_before - 2


def test_order_exceeding_stock_is_rejected(driver, base_url):
    name, email = register_user(driver, base_url)
    driver.get(f"{base_url}/orders")
    Select(wait_for(driver, (By.ID, "user_id"))).select_by_visible_text(f"{name} ({email})")
    Select(driver.find_element(By.ID, "product_id")).select_by_value("3")
    qty = driver.find_element(By.ID, "quantity")
    qty.clear()
    qty.send_keys("100000")
    driver.find_element(By.ID, "order-btn").click()
    assert "Insufficient stock" in flash_text(driver)


def test_insights_page_is_computed(driver, base_url):
    driver.get(f"{base_url}/insights")
    assert page_title(driver) == "Demand Insights"
    rows = driver.find_elements(By.CSS_SELECTOR, "#insights-table tbody tr")
    assert len(rows) >= 1
    assert float(driver.find_element(By.ID, "insight-elapsed").text) > 0


def test_all_backend_services_are_up(driver, base_url):
    driver.get(f"{base_url}/status")
    for service in ("user-service", "product-service", "order-service"):
        row = wait_for(driver, (By.ID, f"status-{service}"))
        assert "UP" in row.text, f"{service} is not healthy: {row.text}"


@pytest.mark.skipif(not os.getenv("DEMO_FAILURE"),
                    reason="Set DEMO_FAILURE=1 to demonstrate failure screenshots")
def test_demo_failure_screenshot(driver, base_url):
    """Deliberately failing test, used once to prove screenshot capture works."""
    driver.get(base_url + "/")
    assert page_title(driver) == "This title does not exist"
