"""
Inventory Service (FastAPI + Redis)
Manages product catalog, stock queries, and atomic stock reservation.
Includes runtime fault-injection controls (/chaos) for SRE alert & tracing drills.
"""

import asyncio
import os
import random
from contextlib import asynccontextmanager
from typing import Optional

import redis
from fastapi import FastAPI, HTTPException
from prometheus_client import Gauge
from pydantic import BaseModel, Field

from shared.json_logger import get_logger
from shared.metrics import setup_metrics
from shared.tracer import setup_tracing

SERVICE_NAME = "inventory-service"
SERVICE_VERSION = os.getenv("APP_VERSION", "1.0.0")
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "") or None

logger = get_logger(SERVICE_NAME)

INVENTORY_STOCK_GAUGE = Gauge(
    "inventory_stock_level",
    "Current stock level per product SKU",
    ["item_id"],
)

DEFAULT_CATALOG = {
    "SKU-K8S-01": {"name": "Kubernetes Architecture Guide", "price": 49.99, "stock": 500},
    "SKU-OBS-02": {"name": "Observability Engineering Kit", "price": 79.99, "stock": 350},
    "SKU-DOC-03": {"name": "Docker Deep Dive Lab Pack", "price": 39.99, "stock": 400},
    "SKU-SLO-04": {"name": "SRE Error Budget Handbook", "price": 59.99, "stock": 250},
}

# In-memory fallback store if Redis is temporarily unreachable
fallback_stock = {k: dict(v) for k, v in DEFAULT_CATALOG.items()}

# Fault injection state (for testing alerts, Loki error logs, and Tempo traces)
chaos_state = {
    "error_rate": 0.0,     # 0.0 to 1.0 probability of HTTP 500
    "latency_ms": 0,       # artificial delay in milliseconds
}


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


def seed_inventory():
    r = get_redis_client()
    if r is None:
        logger.warning("Redis unavailable at startup; using in-memory catalog fallback")
        for sku, data in fallback_stock.items():
            INVENTORY_STOCK_GAUGE.labels(item_id=sku).set(data["stock"])
        return

    for sku, data in DEFAULT_CATALOG.items():
        key = f"inventory:{sku}"
        if not r.exists(key):
            r.hset(
                key,
                mapping={
                    "name": data["name"],
                    "price": str(data["price"]),
                    "stock": str(data["stock"]),
                },
            )
        current_stock = int(r.hget(key, "stock") or data["stock"])
        INVENTORY_STOCK_GAUGE.labels(item_id=sku).set(current_stock)
    logger.info("Inventory catalog initialized in Redis")


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_inventory()
    yield


app = FastAPI(title="ContainerOps Inventory Service", version=SERVICE_VERSION, lifespan=lifespan)
setup_tracing(app, SERVICE_NAME, SERVICE_VERSION)
setup_metrics(app, SERVICE_NAME, logger)


class ReserveRequest(BaseModel):
    item_id: str = Field(..., examples=["SKU-K8S-01"])
    quantity: int = Field(..., gt=0, le=50)


class ChaosConfig(BaseModel):
    error_rate: float = Field(0.0, ge=0.0, le=1.0)
    latency_ms: int = Field(0, ge=0, le=10000)


async def maybe_inject_fault():
    if chaos_state["latency_ms"] > 0:
        jitter = random.uniform(0.8, 1.2)
        await asyncio.sleep((chaos_state["latency_ms"] * jitter) / 1000.0)
    if chaos_state["error_rate"] > 0 and random.random() < chaos_state["error_rate"]:
        logger.error(
            "Injected fault triggered in inventory-service",
            extra={"error_type": "chaos_injected_500"},
        )
        raise HTTPException(status_code=500, detail="Simulated inventory datastore failure")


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


@app.get("/items")
async def list_items():
    await maybe_inject_fault()
    r = get_redis_client()
    items = []
    if r:
        for sku in DEFAULT_CATALOG:
            data = r.hgetall(f"inventory:{sku}")
            if data:
                items.append(
                    {
                        "item_id": sku,
                        "name": data["name"],
                        "price": float(data["price"]),
                        "stock": int(data["stock"]),
                    }
                )
    else:
        for sku, data in fallback_stock.items():
            items.append({"item_id": sku, **data})
    return {"items": items, "count": len(items)}


@app.get("/items/{item_id}")
async def get_item(item_id: str):
    await maybe_inject_fault()
    r = get_redis_client()
    if r:
        data = r.hgetall(f"inventory:{item_id}")
        if not data:
            raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
        return {
            "item_id": item_id,
            "name": data["name"],
            "price": float(data["price"]),
            "stock": int(data["stock"]),
        }
    if item_id not in fallback_stock:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")
    return {"item_id": item_id, **fallback_stock[item_id]}


@app.post("/reserve")
async def reserve_item(req: ReserveRequest):
    await maybe_inject_fault()
    r = get_redis_client()

    if r:
        key = f"inventory:{req.item_id}"
        if not r.exists(key):
            raise HTTPException(status_code=404, detail=f"Item {req.item_id} not found")
        current = int(r.hget(key, "stock") or 0)
        if current < req.quantity:
            # Auto-replenish for continuous demo traffic unless explicitly low
            r.hset(key, "stock", "500")
            current = 500
        new_stock = r.hincrby(key, "stock", -req.quantity)
        price = float(r.hget(key, "price") or 0.0)
        INVENTORY_STOCK_GAUGE.labels(item_id=req.item_id).set(new_stock)
    else:
        if req.item_id not in fallback_stock:
            raise HTTPException(status_code=404, detail=f"Item {req.item_id} not found")
        if fallback_stock[req.item_id]["stock"] < req.quantity:
            fallback_stock[req.item_id]["stock"] = 500
        fallback_stock[req.item_id]["stock"] -= req.quantity
        new_stock = fallback_stock[req.item_id]["stock"]
        price = fallback_stock[req.item_id]["price"]
        INVENTORY_STOCK_GAUGE.labels(item_id=req.item_id).set(new_stock)

    logger.info(
        "Reserved inventory stock",
        extra={"item_id": req.item_id, "quantity": req.quantity},
    )
    return {
        "reserved": True,
        "item_id": req.item_id,
        "quantity": req.quantity,
        "unit_price": price,
        "remaining_stock": new_stock,
    }


@app.post("/chaos")
def configure_chaos(cfg: ChaosConfig):
    chaos_state["error_rate"] = cfg.error_rate
    chaos_state["latency_ms"] = cfg.latency_ms
    logger.warning(f"Updated chaos config: {chaos_state}")
    return {"service": SERVICE_NAME, "chaos": chaos_state}


@app.get("/chaos")
def get_chaos():
    return {"service": SERVICE_NAME, "chaos": chaos_state}
