"""Selenium WebDriver fixtures + automatic screenshots of failed tests.

Environment variables:
  BASE_URL      URL of the ShopSphere frontend   (default http://localhost:8000)
  SELENIUM_URL  Remote WebDriver (Selenium Grid)  (default: local headless Chrome)
"""
import os
from pathlib import Path

import pytest
from selenium import webdriver

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
SELENIUM_URL = os.getenv("SELENIUM_URL")
SCREENSHOT_DIR = Path(__file__).parent / "reports" / "screenshots"


@pytest.fixture(scope="session")
def base_url():
    return BASE_URL


@pytest.fixture(scope="session")
def driver():
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1366,900")
    if SELENIUM_URL:
        drv = webdriver.Remote(command_executor=SELENIUM_URL, options=options)
    else:
        drv = webdriver.Chrome(options=options)
    drv.implicitly_wait(2)
    yield drv
    drv.quit()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """On failure: save a PNG screenshot and embed it in the HTML report."""
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" or not report.failed:
        return
    drv = item.funcargs.get("driver")
    if drv is None:
        return
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SCREENSHOT_DIR / f"{item.name}.png"
    drv.save_screenshot(str(path))
    report.sections.append(("screenshot", f"Saved to {path} (page: {drv.current_url})"))

    html_plugin = item.config.pluginmanager.getplugin("html")
    if html_plugin is not None:
        extras = getattr(report, "extras", [])
        extras.append(html_plugin.extras.png(drv.get_screenshot_as_base64(),
                                              name=item.name))
        extras.append(html_plugin.extras.url(drv.current_url))
        report.extras = extras
