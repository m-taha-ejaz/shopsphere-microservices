"""ShopSphere - Product Service.

Owns the product catalogue and stock levels. order-service calls it to
reserve/release stock, and the frontend calls it to display products.
It also exposes a CPU-intensive /products/insights endpoint, which is the
main target of the load tests and Horizontal Pod Autoscaling.
"""
import hashlib
import os
import socket
import time
from decimal import Decimal, InvalidOperation

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from prometheus_client import CollectorRegistry, Counter, Histogram
from prometheus_flask_exporter import PrometheusMetrics
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

SERVICE_NAME = "product-service"
db = SQLAlchemy()

SEED_PRODUCTS = [
    ("Wireless Mouse", "19.99", 120),
    ("Mechanical Keyboard", "79.50", 60),
    ("27-inch Monitor", "229.00", 25),
    ("USB-C Hub", "34.90", 80),
    ("Noise-Cancelling Headphones", "149.00", 40),
    ("Laptop Stand", "29.99", 70),
]


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    stock = db.Column(db.Integer, nullable=False, default=0)

    def to_dict(self):
        return {"id": self.id, "name": self.name,
                "price": float(self.price), "stock": self.stock}


def seed_products():
    if Product.query.count() > 0:
        return
    for name, price, stock in SEED_PRODUCTS:
        db.session.add(Product(name=name, price=Decimal(price), stock=stock))
    try:
        db.session.commit()
    except IntegrityError:
        # Another replica seeded the table at the same moment - that's fine.
        db.session.rollback()


def init_db(app, retries=20, delay=3):
    """Create tables and seed data, retrying while PostgreSQL starts up."""
    for attempt in range(1, retries + 1):
        try:
            with app.app_context():
                db.create_all()
                seed_products()
            app.logger.info("Database ready (attempt %s)", attempt)
            return
        except (OperationalError, ProgrammingError, IntegrityError) as exc:
            app.logger.warning("DB not ready (attempt %s/%s): %s", attempt, retries, exc)
            time.sleep(delay)
    raise RuntimeError("Could not initialise the database")


def compute_insight(product, work):
    """CPU-bound pricing 'insight' score (PBKDF2 key stretching).

    `work` is the number of hash iterations; more work = more CPU per request.
    """
    digest = hashlib.pbkdf2_hmac(
        "sha256", product.name.encode(), str(product.price).encode(), work
    )
    score = int.from_bytes(digest[:4], "big") % 100
    return {"product_id": product.id, "name": product.name, "demand_score": score}


def _quantity_from(request_json):
    try:
        quantity = int((request_json or {}).get("quantity", 0))
    except (TypeError, ValueError):
        return None
    return quantity if quantity > 0 else None


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI=os.getenv(
            "DATABASE_URL", "postgresql://shop:shop@localhost:5432/shopdb"
        ),
        SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
        APP_VERSION=os.getenv("APP_VERSION", "v1.0.0"),
        INSIGHT_WORK=int(os.getenv("INSIGHT_WORK", "20000")),
    )
    if test_config:
        app.config.update(test_config)

    db.init_app(app)

    registry = CollectorRegistry() if app.config.get("TESTING") else None
    metrics = PrometheusMetrics(app, registry=registry, group_by="url_rule",
                                default_labels={"service": SERVICE_NAME})
    metrics.info("app_info", "Service information",
                 version=app.config["APP_VERSION"], service=SERVICE_NAME)
    stock_reserved = Counter("stock_reserved_units_total",
                             "Units of stock reserved for orders",
                             registry=metrics.registry)
    insight_seconds = Histogram("insight_computation_seconds",
                                "Time spent computing product insights",
                                registry=metrics.registry)

    if app.config.get("TESTING"):
        with app.app_context():
            db.create_all()
            seed_products()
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

    @app.get("/products")
    def list_products():
        products = Product.query.order_by(Product.id).all()
        return jsonify([p.to_dict() for p in products])

    @app.get("/products/<int:product_id>")
    def get_product(product_id):
        product = db.session.get(Product, product_id)
        if product is None:
            return jsonify(error="Product not found"), 404
        return jsonify(product.to_dict())

    @app.post("/products")
    def create_product():
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        try:
            price = Decimal(str(data.get("price")))
            stock = int(data.get("stock", 0))
        except (InvalidOperation, TypeError, ValueError):
            return jsonify(error="'price' must be a number and 'stock' an integer"), 400
        if not name or price <= 0 or stock < 0:
            return jsonify(error="'name', a positive 'price' and 'stock' >= 0 are required"), 400

        product = Product(name=name, price=price, stock=stock)
        db.session.add(product)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(error="A product with this name already exists"), 409
        return jsonify(product.to_dict()), 201

    @app.post("/products/<int:product_id>/reserve")
    def reserve_stock(product_id):
        """Atomically decrement stock. Called by order-service."""
        quantity = _quantity_from(request.get_json(silent=True))
        if quantity is None:
            return jsonify(error="'quantity' must be a positive integer"), 400
        # SELECT ... FOR UPDATE locks the row so concurrent orders can't oversell.
        product = (db.session.query(Product).filter_by(id=product_id)
                   .with_for_update().first())
        if product is None:
            db.session.rollback()
            return jsonify(error="Product not found"), 404
        if product.stock < quantity:
            db.session.rollback()
            return jsonify(error="Insufficient stock", available=product.stock), 409
        product.stock -= quantity
        db.session.commit()
        stock_reserved.inc(quantity)
        return jsonify(product.to_dict())

    @app.post("/products/<int:product_id>/release")
    def release_stock(product_id):
        """Compensating action: give stock back if an order could not be saved."""
        quantity = _quantity_from(request.get_json(silent=True))
        if quantity is None:
            return jsonify(error="'quantity' must be a positive integer"), 400
        product = (db.session.query(Product).filter_by(id=product_id)
                   .with_for_update().first())
        if product is None:
            db.session.rollback()
            return jsonify(error="Product not found"), 404
        product.stock += quantity
        db.session.commit()
        return jsonify(product.to_dict())

    @app.get("/products/insights")
    def insights():
        """CPU-intensive analytics endpoint used for load testing / HPA."""
        try:
            work = int(request.args.get("work", app.config["INSIGHT_WORK"]))
        except ValueError:
            return jsonify(error="'work' must be an integer"), 400
        work = max(1, min(work, 500_000))
        started = time.perf_counter()
        with insight_seconds.time():
            results = [compute_insight(p, work)
                       for p in Product.query.order_by(Product.id).all()]
        return jsonify(
            insights=results,
            work=work,
            elapsed_ms=round((time.perf_counter() - started) * 1000, 2),
            pod=socket.gethostname(),
        )

    return app
