"""Locust workload for ShopSphere (CSC418 lab project, Muhammad Taha Ejaz, FA23-BCT-028).

Simulates shoppers using the real UI routes of the frontend, which fan out to
all backend services:

    GET  /           catalogue           -> product-service
    GET  /insights   demand analytics    -> product-service (CPU heavy)
    GET  /users      user list           -> user-service
    GET  /orders     order page          -> order-, user- and product-service
    POST /users      register a user     -> user-service
    POST /orders     place an order      -> order-service -> user- and product-service

The load goes up in steps (StepLoad below), from normal to increased workload.
Run it the same way with the HPA disabled and enabled to compare the two.
"""
import os
import random
import re
import uuid

from locust import HttpUser, LoadTestShape, between, task

# Workload profile, chosen by load/run_locust.sh (defaults = the "light" profile):
#   INSIGHT_WORK  hash iterations per /insights request (CPU cost in product-service)
#   STEPS         "users:seconds,..." for the step-load shape
INSIGHT_WORK = int(os.getenv("INSIGHT_WORK", "40000"))
STEPS = os.getenv("STEPS", "5:60,10:60,20:90,30:120")
PRODUCT_IDS = range(1, 7)     # the 6 seeded products
USER_ID_RE = re.compile(r"registered with ID (\d+)")


class Shopper(HttpUser):
    wait_time = between(1, 2)  # think time between page views

    def on_start(self):
        """Every simulated shopper registers once, so it can place orders later."""
        self.user_id = None
        self._register(name="POST /users (register) [on_start]")

    def _register(self, name):
        tag = uuid.uuid4().hex[:10]
        with self.client.post("/users", data={"name": f"Locust {tag}", "email": f"locust-{tag}@test.local"},
                              name=name, catch_response=True) as resp:
            match = USER_ID_RE.search(resp.text or "")
            if resp.status_code == 200 and match:
                self.user_id = self.user_id or int(match.group(1))
                resp.success()
            else:  # status 0 = connection error (reset/refused/timeout)
                resp.failure(f"registration not confirmed (HTTP {resp.status_code})")

    @task(5)
    def browse_catalogue(self):
        with self.client.get("/", name="GET / (catalogue)", catch_response=True) as resp:
            if resp.status_code == 200 and "Product Catalogue" not in resp.text:
                resp.failure("catalogue page without products")

    @task(3)
    def view_insights(self):
        self.client.get(f"/insights?work={INSIGHT_WORK}", name="GET /insights (CPU heavy)")

    @task(2)
    def view_users(self):
        self.client.get("/users", name="GET /users")

    @task(1)
    def view_orders(self):
        self.client.get("/orders", name="GET /orders")

    @task(1)
    def register(self):
        self._register(name="POST /users (register)")

    @task(1)
    def place_order(self):
        if not self.user_id:
            return
        form = {"user_id": self.user_id, "product_id": random.choice(PRODUCT_IDS), "quantity": 1}
        with self.client.post("/orders", data=form, name="POST /orders (place order)",
                              catch_response=True) as resp:
            if resp.status_code == 200 and "confirmed" in resp.text:
                resp.success()
            elif resp.status_code == 200:
                resp.failure("order rejected by the application")
            # other codes and connection errors (status 0) are counted as failures by Locust


class StepLoad(LoadTestShape):
    """Normal -> increased workload, in steps long enough for the HPA to react."""

    # (concurrent users, seconds at that level), first step = normal workload
    steps = [tuple(int(v) for v in step.split(":")) for step in STEPS.split(",")]
    spawn_rate = 5

    def tick(self):
        elapsed = self.get_run_time()
        for users, duration in self.steps:
            if elapsed < duration:
                return users, self.spawn_rate
            elapsed -= duration
        return None  # stop the test after the last step
