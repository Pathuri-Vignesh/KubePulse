"""
Order Service (FastAPI + HTTPX + Redis)
Validates and creates customer orders by reserving inventory from inventory-service,
persists order records in Redis, and exposes custom business + RED Prometheus metrics.
"""

import asyncio
import json
import os
import random
import uuid
from datetime import datetime, timezone
from typing import Optional

import httpx
import redis
from fastapi import FastAPI, HTTPException
from prometheus_client import Counter
from pydantic import BaseModel, Field

from shared.json_logger import get_logger
from shared.metrics import setup_metrics
from shared.tracer import setup_tracing

SERVICE_NAME = "order-service"
SERVICE_VERSION = os.getenv("APP_VERSION", "1.0.0")
INVENTORY_SERVICE_URL = os.getenv("INVENTORY_SERVICE_URL", "http://inventory-service:8002")
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "") or None

logger = get_logger(SERVICE_NAME)

ORDERS_CREATED_TOTAL = Counter(
    "orders_created_total",
    "Total orders processed by status",
    ["status"],
)

fallback_orders = {}
chaos_state = {"error_rate": 0.0, "latency_ms": 0}


def get_redis_client() -> Optional[redis.Redis]:
    try:
        client = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            password=REDIS_PASSWORD,
            decode_responses=True,
            socket_connect_timeout=1.5,
            socket_timeout=1.5,
        )
        client.ping()
        return client
    except Exception:
        return None


app = FastAPI(title="ContainerOps Order Service", version=SERVICE_VERSION)
setup_tracing(app, SERVICE_NAME, SERVICE_VERSION)
setup_metrics(app, SERVICE_NAME, logger)


class OrderRequest(BaseModel):
    item_id: str = Field(..., examples=["SKU-K8S-01"])
    quantity: int = Field(1, gt=0, le=50)
    customer_id: str = Field("cust-101")


class ChaosConfig(BaseModel):
    error_rate: float = Field(0.0, ge=0.0, le=1.0)
    latency_ms: int = Field(0, ge=0, le=10000)


async def maybe_inject_fault():
    if chaos_state["latency_ms"] > 0:
        jitter = random.uniform(0.8, 1.2)
        await asyncio.sleep((chaos_state["latency_ms"] * jitter) / 1000.0)
    if chaos_state["error_rate"] > 0 and random.random() < chaos_state["error_rate"]:
        ORDERS_CREATED_TOTAL.labels(status="failed").inc()
        logger.error(
            "Injected fault triggered in order-service",
            extra={"error_type": "chaos_injected_500"},
        )
        raise HTTPException(status_code=500, detail="Simulated order processing failure")


@app.get("/healthz")
def healthz():
    return {"status": "ok", "service": SERVICE_NAME, "version": SERVICE_VERSION}


@app.get("/readyz")
def readyz():
    r = get_redis_client()
    return {
        "status": "ready",
        "service": SERVICE_NAME,
        "redis_connected": r is not None,
    }


@app.post("/orders", status_code=201)
async def create_order(req: OrderRequest):
    await maybe_inject_fault()

    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            inv_resp = await client.post(
                f"{INVENTORY_SERVICE_URL}/reserve",
                json={"item_id": req.item_id, "quantity": req.quantity},
            )
    except httpx.RequestError as exc:
        ORDERS_CREATED_TOTAL.labels(status="failed").inc()
        logger.error(
            f"Failed to contact inventory-service: {exc}",
            extra={"order_id": order_id, "downstream": "inventory-service", "error_type": "downstream_unreachable"},
        )
        raise HTTPException(status_code=503, detail="Inventory service unavailable")

    if inv_resp.status_code == 404:
        ORDERS_CREATED_TOTAL.labels(status="rejected").inc()
        raise HTTPException(status_code=404, detail=f"Unknown item {req.item_id}")

    if inv_resp.status_code >= 500:
        ORDERS_CREATED_TOTAL.labels(status="failed").inc()
        logger.error(
            f"inventory-service returned HTTP {inv_resp.status_code}",
            extra={"order_id": order_id, "downstream": "inventory-service", "error_type": "downstream_5xx"},
        )
        raise HTTPException(status_code=502, detail="Inventory reservation failed upstream")

    inv_data = inv_resp.json()
    order_record = {
        "order_id": order_id,
        "customer_id": req.customer_id,
        "item_id": req.item_id,
        "quantity": req.quantity,
        "total_price": round(inv_data["unit_price"] * req.quantity, 2),
        "status": "CONFIRMED",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    r = get_redis_client()
    if r:
        r.setex(f"order:{order_id}", 3600, json.dumps(order_record))
    else:
        fallback_orders[order_id] = order_record

    ORDERS_CREATED_TOTAL.labels(status="confirmed").inc()
    logger.info(
        "Order confirmed",
        extra={"order_id": order_id, "item_id": req.item_id, "quantity": req.quantity},
    )
    return order_record


@app.get("/orders/{order_id}")
async def get_order(order_id: str):
    await maybe_inject_fault()
    r = get_redis_client()
    if r:
        raw = r.get(f"order:{order_id}")
        if raw:
            return json.loads(raw)
    if order_id in fallback_orders:
        return fallback_orders[order_id]
    raise HTTPException(status_code=404, detail=f"Order {order_id} not found")


@app.post("/chaos")
def configure_chaos(cfg: ChaosConfig):
    chaos_state["error_rate"] = cfg.error_rate
    chaos_state["latency_ms"] = cfg.latency_ms
    logger.warning(f"Updated chaos config: {chaos_state}")
    return {"service": SERVICE_NAME, "chaos": chaos_state}


@app.get("/chaos")
def get_chaos():
    return {"service": SERVICE_NAME, "chaos": chaos_state}
