"""ShopSphere - Order Service.

Places orders. To do that it depends on BOTH other services:
  1. user-service    -> checks the customer exists
  2. product-service -> reads the price and reserves stock
Then it stores the order in PostgreSQL. If saving fails after stock was
reserved, it calls product-service again to release the stock (compensation).
"""
import os
import socket
import time
from datetime import datetime, timezone
from decimal import Decimal

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from prometheus_client import CollectorRegistry, Counter
from prometheus_flask_exporter import PrometheusMetrics
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

import clients

SERVICE_NAME = "order-service"
db = SQLAlchemy()


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=False)
    user_name = db.Column(db.String(120), nullable=False)
    product_id = db.Column(db.Integer, nullable=False)
    product_name = db.Column(db.String(120), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    total_price = db.Column(db.Numeric(12, 2), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="CONFIRMED")
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "user_id": self.user_id,
            "user_name": self.user_name,
            "product_id": self.product_id,
            "product_name": self.product_name,
            "quantity": self.quantity,
            "total_price": float(self.total_price),
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def init_db(app, retries=20, delay=3):
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
            app.logger.info("Database ready (attempt %s)", attempt)
            return
        except (OperationalError, ProgrammingError, IntegrityError) as exc:
            app.logger.warning("DB not ready (attempt %s/%s): %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Could not initialise the database")


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI=os.getenv(
            "DATABASE_URL", "postgresql://shop:shop@localhost:5432/shopdb"
        ),
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        APP_VERSION=os.getenv("APP_VERSION", "v1.0.0"),
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)

    registry = CollectorRegistry() if app.config.get("TESTING") else None
    metrics = PrometheusMetrics(app, registry=registry, group_by="url_rule",
                                default_labels={"service": SERVICE_NAME})
    metrics.info("app_info", "Service information",
                 version=app.config["APP_VERSION"], service=SERVICE_NAME)
    orders_total = Counter("orders_created_total", "Orders placed, by outcome",
                           ["outcome"], registry=metrics.registry)

    if app.config.get("TESTING"):
        with app.app_context():
            db.create_all()
    else:
        init_db(app)

    @app.get("/health")
    def health():
        return jsonify(status="UP", service=SERVICE_NAME,
                       version=app.config["APP_VERSION"], pod=socket.gethostname())

    @app.get("/ready")
    def ready():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify(status="READY")
        except Exception as exc:  # noqa: BLE001
            return jsonify(status="NOT_READY", error=str(exc)), 503

    @app.get("/orders")
    def list_orders():
        orders = Order.query.order_by(Order.id.desc()).all()
        return jsonify([o.to_dict() for o in orders])

    @app.get("/orders/<int:order_id>")
    def get_order(order_id):
        order = db.session.get(Order, order_id)
        if order is None:
            return jsonify(error="Order not found"), 404
        return jsonify(order.to_dict())

    @app.post("/orders")
    def create_order():
        data = request.get_json(silent=True) or {}
        try:
            user_id = int(data.get("user_id"))
            product_id = int(data.get("product_id"))
            quantity = int(data.get("quantity", 1))
        except (TypeError, ValueError):
            return jsonify(error="'user_id', 'product_id' and 'quantity' must be integers"), 400
        if quantity <= 0:
            return jsonify(error="'quantity' must be at least 1"), 400

        try:
            user = clients.get_user(user_id)
            if user is None:
                orders_total.labels("rejected").inc()
                return jsonify(error=f"User {user_id} does not exist"), 404

            product = clients.get_product(product_id)
            if product is None:
                orders_total.labels("rejected").inc()
                return jsonify(error=f"Product {product_id} does not exist"), 404

            ok, payload = clients.reserve_stock(product_id, quantity)
            if not ok:
                orders_total.labels("rejected").inc()
                return jsonify(error=payload.get("error", "Could not reserve stock"),
                               available=payload.get("available")), 409
        except clients.UpstreamError as exc:
            orders_total.labels("failed").inc()
            return jsonify(error="A dependent service is unavailable", detail=str(exc)), 503

        order = Order(
            user_id=user_id,
            user_name=user["name"],
            product_id=product_id,
            product_name=product["name"],
            quantity=quantity,
            total_price=Decimal(str(product["price"])) * quantity,
        )
        db.session.add(order)
        try:
            db.session.commit()
        except Exception:  # noqa: BLE001 - any DB failure triggers compensation
            db.session.rollback()
            try:
                clients.release_stock(product_id, quantity)
            except clients.UpstreamError:
                app.logger.error("Failed to release %s units of product %s",
                                 quantity, product_id)
            orders_total.labels("failed").inc()
            return jsonify(error="Order could not be saved"), 500

        orders_total.labels("confirmed").inc()
        return jsonify(order.to_dict()), 201

    return app
