"""
Standardized Prometheus RED (Rate, Errors, Duration) metrics middleware.

Verified metric names and labels exposed on GET /metrics:
1. http_requests_total{service, method, endpoint, status}
2. http_request_duration_seconds_bucket{service, method, endpoint, le}
3. http_requests_in_progress{service, method, endpoint}

Why explicit histogram buckets?
Default Prometheus buckets top out poorly for microservice latency SLOs (p99 < 500ms).
Custom buckets (5ms to 5s) provide sharp resolution around 100ms, 250ms, and 500ms
so histogram_quantile(0.95 / 0.99, ...) produces accurate SLO measurements.
"""

import time
from fastapi import FastAPI, Request, Response
from prometheus_client import (
    Counter,
    Gauge,
    Histogram,
    CONTENT_TYPE_LATEST,
    generate_latest,
)

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total HTTP requests handled by the service",
    ["service", "method", "endpoint", "status"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["service", "method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 2.5, 5.0),
)

HTTP_REQUESTS_IN_PROGRESS = Gauge(
    "http_requests_in_progress",
    "Number of in-flight HTTP requests",
    ["service", "method", "endpoint"],
)

# Paths excluded from business request counters to prevent scrape noise in SLI math
EXCLUDED_METRIC_PATHS = {"/metrics", "/healthz", "/readyz"}


def _normalize_endpoint(request: Request) -> str:
    """Use route template (e.g., /orders/{order_id}) to prevent high-cardinality explosion."""
    route = request.scope.get("route")
    if route and hasattr(route, "path"):
        return route.path
    return request.url.path


def setup_metrics(app: FastAPI, service_name: str, logger=None):
    @app.middleware("http")
    async def prometheus_red_middleware(request: Request, call_next):
        path = request.url.path
        if path in EXCLUDED_METRIC_PATHS:
            return await call_next(request)

        method = request.method
        endpoint = _normalize_endpoint(request)
        start = time.perf_counter()
        HTTP_REQUESTS_IN_PROGRESS.labels(
            service=service_name, method=method, endpoint=endpoint
        ).inc()

        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        except Exception:
            status_code = 500
            raise
        finally:
            duration = time.perf_counter() - start
            # Re-evaluate endpoint after routing resolves path params
            endpoint = _normalize_endpoint(request)
            HTTP_REQUESTS_TOTAL.labels(
                service=service_name,
                method=method,
                endpoint=endpoint,
                status=str(status_code),
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                service=service_name,
                method=method,
                endpoint=endpoint,
            ).observe(duration)
            HTTP_REQUESTS_IN_PROGRESS.labels(
                service=service_name, method=method, endpoint=endpoint
            ).dec()

            if logger:
                log_fn = logger.error if status_code >= 500 else logger.info
                log_fn(
                    "http_request_completed",
                    extra={
                        "method": method,
                        "path": path,
                        "status_code": status_code,
                        "duration_ms": round(duration * 1000, 2),
                    },
                )

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
