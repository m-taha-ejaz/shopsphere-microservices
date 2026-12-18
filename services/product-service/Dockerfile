# ShopSphere - product-service
# Author: Muhammad Taha Ejaz (FA23-BCT-028) - CSC418 DevOps for Cloud Computing
FROM python:3.12-slim

LABEL org.opencontainers.image.title="shopsphere-product-service" \
      org.opencontainers.image.description="Product catalogue and stock microservice" \
      org.opencontainers.image.authors="Muhammad Taha Ejaz (FA23-BCT-028)"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=5002

WORKDIR /app

# Install dependencies first so this layer is cached between code changes
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Run as an unprivileged user (security best practice)
RUN useradd --create-home --uid 10001 appuser && chown -R appuser /app
USER appuser

EXPOSE 5002

# Used by docker compose; Kubernetes uses its own liveness/readiness probes
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,os; urllib.request.urlopen('http://localhost:'+os.environ['PORT']+'/health', timeout=2)"

# One worker process per container: we scale by adding pods (HPA), not processes
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 60 --graceful-timeout 15 --access-logfile - 'app:create_app()'"]
