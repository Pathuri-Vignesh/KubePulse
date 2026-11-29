"""
API Gateway (FastAPI)
Public entry point for ContainerOps. Routes catalog queries to inventory-service
and order workflows to order-service, propagating OpenTelemetry W3C TraceContext
headers automatically via HTTPX instrumentation.
"""

import asyncio
import os
import random

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from shared.json_logger import get_logger
from shared.metrics import setup_metrics
from shared.tracer import setup_tracing

SERVICE_NAME = "api-gateway"
SERVICE_VERSION = os.getenv("APP_VERSION", "1.0.0")
ORDER_SERVICE_URL = os.getenv("ORDER_SERVICE_URL", "http://order-service:8001")
INVENTORY_SERVICE_URL = os.getenv("INVENTORY_SERVICE_URL", "http://inventory-service:8002")

logger = get_logger(SERVICE_NAME)
chaos_state = {"error_rate": 0.0, "latency_ms": 0}

app = FastAPI(
    title="ContainerOps API Gateway",
    version=SERVICE_VERSION,
    description="Docker-Driven Kubernetes Microservices Platform with Full Observability",
)
setup_tracing(app, SERVICE_NAME, SERVICE_VERSION)
setup_metrics(app, SERVICE_NAME, logger)


class CheckoutRequest(BaseModel):
    item_id: str = Field("SKU-K8S-01")
    quantity: int = Field(1, gt=0, le=50)
    customer_id: str = Field("cust-101")


class ChaosConfig(BaseModel):
    error_rate: float = Field(0.0, ge=0.0, le=1.0)
    latency_ms: int = Field(0, ge=0, le=10000)


async def maybe_inject_fault():
    if chaos_state["latency_ms"] > 0:
        await asyncio.sleep(chaos_state["latency_ms"] / 1000.0)
    if chaos_state["error_rate"] > 0 and random.random() < chaos_state["error_rate"]:
        logger.error(
            "Injected fault triggered in api-gateway",
            extra={"error_type": "chaos_injected_500"},
        )
        raise HTTPException(status_code=500, detail="Simulated API Gateway internal error")


@app.get("/")
def root():
    return {
        "platform": "ContainerOps",
        "service": SERVICE_NAME,
        "version": SERVICE_VERSION,
        "endpoints": [
            "GET /api/catalog",
            "POST /api/orders",
            "GET /api/orders/{order_id}",
            "GET /api/simulate/error",
            "POST /chaos",
            "GET /metrics",
        ],
    }


@app.get("/healthz")
def healthz():
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}


@app.get("/readyz")
async def readyz():
    checks = {}
    async with httpx.AsyncClient(timeout=1.5) as client:
        for name, url in (
            ("order-service", f"{ORDER_SERVICE_URL}/healthz"),
            ("inventory-service", f"{INVENTORY_SERVICE_URL}/healthz"),
        ):
            try:
                r = await client.get(url)
                checks[name] = r.status_code == 200
            except Exception:
                checks[name] = False
    return {"status": "ready", "service": SERVICE_NAME, "downstreams": checks}


@app.get("/api/catalog")
async def get_catalog():
    await maybe_inject_fault()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{INVENTORY_SERVICE_URL}/items")
    except httpx.RequestError as exc:
        logger.error(
            f"Downstream inventory-service unreachable: {exc}",
            extra={"downstream": "inventory-service", "error_type": "downstream_unreachable"},
        )
        raise HTTPException(status_code=503, detail="Inventory service unreachable")

    if resp.status_code >= 500:
        raise HTTPException(status_code=502, detail="Inventory service error")
    return resp.json()


@app.post("/api/orders", status_code=201)
async def place_order(req: CheckoutRequest):
    await maybe_inject_fault()
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.post(f"{ORDER_SERVICE_URL}/orders", json=req.model_dump())
    except httpx.RequestError as exc:
        logger.error(
            f"Downstream order-service unreachable: {exc}",
            extra={"downstream": "order-service", "error_type": "downstream_unreachable"},
        )
        raise HTTPException(status_code=503, detail="Order service unreachable")

    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    return resp.json()


@app.get("/api/orders/{order_id}")
async def fetch_order(order_id: str):
    await maybe_inject_fault()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{ORDER_SERVICE_URL}/orders/{order_id}")
    except httpx.RequestError as exc:
        logger.error(
            f"Downstream order-service unreachable: {exc}",
            extra={"downstream": "order-service", "error_type": "downstream_unreachable"},
        )
        raise HTTPException(status_code=503, detail="Order service unreachable")

    if resp.status_code >= 400:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    return resp.json()


@app.get("/api/simulate/error")
async def simulate_500():
    """Deterministic HTTP 500 endpoint for testing alerting rules and Loki log queries."""
    logger.error(
        "Deterministic HTTP 500 simulated via /api/simulate/error",
        extra={"error_type": "manual_500_simulation"},
    )
    raise HTTPException(status_code=500, detail="Deterministic 500 error for observability verification")


@app.post("/chaos")
def configure_chaos(cfg: ChaosConfig):
    chaos_state["error_rate"] = cfg.error_rate
    chaos_state["latency_ms"] = cfg.latency_ms
    logger.warning(f"Updated chaos config: {chaos_state}")
    return {"service": SERVICE_NAME, "chaos": chaos_state}


@app.get("/chaos")
def get_chaos():
    return {"service": SERVICE_NAME, "chaos": chaos_state}
