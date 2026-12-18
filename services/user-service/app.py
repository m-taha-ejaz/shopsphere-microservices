"""ShopSphere - User Service.

Owns customer accounts. Other services (order-service, frontend) call it over
HTTP to create, list and validate users. Data is persisted in PostgreSQL.
"""
import os
import socket
import time
from datetime import datetime, timezone

from flask import Flask, jsonify, request
from flask_sqlalchemy import SQLAlchemy
from prometheus_client import CollectorRegistry, Counter
from prometheus_flask_exporter import PrometheusMetrics
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError

SERVICE_NAME = "user-service"
db = SQLAlchemy()


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    def to_dict(self):
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


def init_db(app, retries=20, delay=3):
    """Create tables, retrying while PostgreSQL is still starting up."""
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

    # A private registry in tests avoids "duplicated timeseries" errors when
    # several app instances are created in the same process.
    registry = CollectorRegistry() if app.config.get("TESTING") else None
    metrics = PrometheusMetrics(app, registry=registry, group_by="url_rule",
                                default_labels={"service": SERVICE_NAME})
    metrics.info("app_info", "Service information",
                 version=app.config["APP_VERSION"], service=SERVICE_NAME)
    users_created = Counter("users_created_total", "Users created",
                            registry=metrics.registry)

    if app.config.get("TESTING"):
        with app.app_context():
            db.create_all()
    else:
        init_db(app)

    @app.get("/health")
    def health():
        """Liveness probe: the process is up."""
        return jsonify(status="UP", service=SERVICE_NAME,
                       version=app.config["APP_VERSION"], pod=socket.gethostname())

    @app.get("/ready")
    def ready():
        """Readiness probe: the service can reach its database."""
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify(status="READY")
        except Exception as exc:  # noqa: BLE001
            return jsonify(status="NOT_READY", error=str(exc)), 503

    @app.get("/users")
    def list_users():
        users = User.query.order_by(User.id).all()
        return jsonify([u.to_dict() for u in users])

    @app.get("/users/<int:user_id>")
    def get_user(user_id):
        user = db.session.get(User, user_id)
        if user is None:
            return jsonify(error="User not found"), 404
        return jsonify(user.to_dict())

    @app.post("/users")
    def create_user():
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        email = (data.get("email") or "").strip().lower()
        if not name or not email:
            return jsonify(error="Both 'name' and 'email' are required"), 400
        if "@" not in email or "." not in email.split("@")[-1]:
            return jsonify(error="Invalid email address"), 400

        user = User(name=name, email=email)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return jsonify(error="A user with this email already exists"), 409
        users_created.inc()
        return jsonify(user.to_dict()), 201

    return app

def broken_function(:
