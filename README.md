# ShopSphere – Microservices DevOps Project

**CSC418 – DevOps for Cloud Computing · Lab Project**
**Student:** Muhammad Taha Ejaz · **Reg. No:** FA23-BCT-028

ShopSphere is a small e-commerce application made of interdependent Python (Flask)
microservices with a PostgreSQL database. It is the workload for a complete
CI/CD + Kubernetes + monitoring pipeline (Jenkins, Docker, Minikube, Prometheus, Grafana).

## Architecture

| Service | Port | Responsibility | Depends on |
|---|---|---|---|
| `frontend` | 5000 | Web UI (server-rendered) | user, product, order services |
| `user-service` | 5001 | Customer accounts | PostgreSQL |
| `product-service` | 5002 | Catalogue, stock, CPU-heavy `/products/insights` | PostgreSQL |
| `order-service` | 5003 | Places orders: validates user, reserves stock, saves order | user-service, product-service, PostgreSQL |
| `postgres` | 5432 | Persistent storage | – |

```
Browser ──► frontend ──► user-service ───────────┐
                 │──────► product-service ───────┤──► PostgreSQL
                 └──────► order-service ─┬─► user-service
                                         ├─► product-service
                                         └───────────────────┘
```

Every service exposes `/health` (liveness), `/ready` (readiness) and `/metrics` (Prometheus).

## Run locally

```bash
docker compose up -d --build          # UI on http://localhost:8000
docker compose down -v
```

## Tests

```bash
# unit tests (per service)
cd services/user-service && pip install -r requirements-dev.txt && pytest

# functional Selenium tests against the running stack
docker compose -f docker-compose.yml -f docker-compose.test.yml up -d --build --wait
docker compose -f docker-compose.yml -f docker-compose.test.yml run --rm functional-tests
```

_Pipeline triggered automatically via GitHub webhook._
