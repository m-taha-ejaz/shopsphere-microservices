"""ShopSphere - Frontend (web UI).

Server-rendered Flask UI. Holds no data of its own: every page is built by
calling user-service, product-service and order-service over HTTP.
"""
import os
import socket

from flask import Flask, flash, jsonify, redirect, render_template, request, url_for
from prometheus_client import CollectorRegistry
from prometheus_flask_exporter import PrometheusMetrics

import api

SERVICE_NAME = "frontend"


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev-only-change-me"),
        APP_VERSION=os.getenv("APP_VERSION", "v1.0.0"),
        STUDENT_NAME=os.getenv("STUDENT_NAME", "Muhammad Taha Ejaz"),
        STUDENT_REG=os.getenv("STUDENT_REG", "FA23-BCT-028"),
    )
    if test_config:
        app.config.update(test_config)

    registry = CollectorRegistry() if app.config.get("TESTING") else None
    metrics = PrometheusMetrics(app, registry=registry, group_by="url_rule",
                                default_labels={"service": SERVICE_NAME})
    metrics.info("app_info", "Service information",
                 version=app.config["APP_VERSION"], service=SERVICE_NAME)

    @app.context_processor
    def inject_globals():
        return {
            "app_version": app.config["APP_VERSION"],
            "pod_name": socket.gethostname(),
            "student_name": app.config["STUDENT_NAME"],
            "student_reg": app.config["STUDENT_REG"],
        }

    @app.errorhandler(api.ServiceUnavailable)
    def service_unavailable(exc):
        return render_template("error.html", message=str(exc)), 503

    @app.get("/health")
    def health():
        return jsonify(status="UP", service=SERVICE_NAME,
                       version=app.config["APP_VERSION"], pod=socket.gethostname())

    @app.get("/ready")
    def ready():
        return jsonify(status="READY")

    @app.get("/")
    def index():
        return render_template("index.html", products=api.list_products())

    @app.get("/users")
    def users():
        return render_template("users.html", users=api.list_users())

    @app.post("/users")
    def register_user():
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        try:
            user = api.create_user(name, email)
            flash(f"User '{user['name']}' registered with ID {user['id']}.", "success")
        except api.ApiError as exc:
            flash(f"Registration failed: {exc}", "error")
        return redirect(url_for("users"))

    @app.get("/orders")
    def orders():
        return render_template(
            "orders.html",
            orders=api.list_orders(),
            users=api.list_users(),
            products=api.list_products(),
        )

    @app.post("/orders")
    def place_order():
        try:
            user_id = int(request.form.get("user_id", ""))
            product_id = int(request.form.get("product_id", ""))
            quantity = int(request.form.get("quantity", "1"))
        except ValueError:
            flash("Order failed: please choose a user, a product and a quantity.", "error")
            return redirect(url_for("orders"))
        try:
            order = api.create_order(user_id, product_id, quantity)
            flash(f"Order #{order['id']} confirmed: {order['quantity']} x "
                  f"{order['product_name']} for {order['user_name']} "
                  f"(total ${order['total_price']:.2f}).", "success")
        except api.ApiError as exc:
            flash(f"Order failed: {exc}", "error")
        return redirect(url_for("orders"))

    @app.get("/insights")
    def insights():
        work = request.args.get("work", type=int)
        return render_template("insights.html", data=api.product_insights(work))

    @app.get("/status")
    def status():
        return render_template("status.html", services=api.backend_health())

    return app
