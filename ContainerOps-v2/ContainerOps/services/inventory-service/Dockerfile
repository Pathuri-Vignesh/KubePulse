# syntax=docker/dockerfile:1.7
# Multi-stage Dockerfile for inventory-service
# Stage 1 (builder): installs dependencies into an isolated virtual environment
# Stage 2 (runtime): minimal slim image running as non-root user (UID 10001)

FROM python:3.11-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY inventory-service/requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

FROM python:3.11-slim AS runtime

ARG APP_VERSION=1.0.0
LABEL org.opencontainers.image.title="containerops-inventory-service" \
      org.opencontainers.image.version="${APP_VERSION}" \
      org.opencontainers.image.description="Inventory microservice with OpenTelemetry and Prometheus instrumentation"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_VERSION="${APP_VERSION}" \
    PYTHONPATH="/app"

RUN groupadd --gid 10001 appgroup && \
    useradd --uid 10001 --gid appgroup --shell /sbin/nologin --create-home appuser

WORKDIR /app
COPY --from=builder /opt/venv /opt/venv
COPY --chown=appuser:appgroup shared/ /app/shared/
COPY --chown=appuser:appgroup inventory-service/main.py /app/main.py

USER appuser
EXPOSE 8002

HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8002/healthz', timeout=2)" || exit 1

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8002", "--no-access-log"]
