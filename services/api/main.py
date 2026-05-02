"""
services/api/main.py

tensor_crew FastAPI application entry-point.

Routers registered here (stubs — full implementations follow in later priorities):
    /health          — liveness + readiness probe
    /api/v1/incidents  — CRUD for citizen-reported incidents
    /api/v1/predict    — LSTM disruption severity forecast
    /api/v1/reroute    — Traffic rerouting suggestions
    /api/v1/cascade    — Cascade simulation trigger
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

log = logging.getLogger("uvicorn.error")

# ─── Lifespan: startup / shutdown hooks ──────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise shared resources on startup; clean up on shutdown."""
    log.info("tensor_crew API starting up …")
    # Future: initialise DB pool, Redis, Kafka producer, pre-warm ML models
    yield
    log.info("tensor_crew API shutting down …")


# ─── Application ─────────────────────────────────────────────────────────────

app = FastAPI(
    title="tensor_crew — Self-Healing Urban Digital Twin",
    description=(
        "Event-aware urban infrastructure API. "
        "Provides cascade simulation, disruption forecasting, "
        "incident management, and traffic rerouting."
    ),
    version="0.1.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# ─── Structured Logging ─────────────────────────────────────────────────────
from services.api.logging_config import register_logging
register_logging(app)

# ─── Global Error Handlers ──────────────────────────────────────────────────
from services.api.errors import register_error_handlers
register_error_handlers(app)

# ─── CORS ────────────────────────────────────────────────────────────────────

_cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:3001").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins + ["*"],  # dev: permissive; tighten in prod
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Health endpoints ─────────────────────────────────────────────────────────

_START_TIME = time.time()


@app.get("/health", tags=["ops"], summary="Deep health check — DB, Redis, Kafka, Neo4j")
async def health() -> Dict[str, Any]:
    """
    Checks connectivity to all backing services.
    Returns 200 with per-service status when the API process is alive.
    """
    checks: Dict[str, str] = {}

    # PostgreSQL
    try:
        from services.api.database import AsyncSessionLocal
        async with AsyncSessionLocal() as session:
            await session.execute(__import__("sqlalchemy").text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error: {e}"

    # Redis
    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379"), decode_responses=True)
        await r.ping()
        await r.close()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    # Kafka
    try:
        from aiokafka import AIOKafkaProducer
        p = AIOKafkaProducer(bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"))
        await p.start()
        await p.stop()
        checks["kafka"] = "ok"
    except Exception as e:
        checks["kafka"] = f"error: {e}"

    # Neo4j
    try:
        from neo4j import AsyncGraphDatabase
        driver = AsyncGraphDatabase.driver(
            os.getenv("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", "tensor_dev")),
        )
        async with driver.session() as session:
            await session.run("RETURN 1")
        await driver.close()
        checks["neo4j"] = "ok"
    except Exception as e:
        checks["neo4j"] = f"error: {e}"

    all_ok = all(v == "ok" for v in checks.values())

    return {
        "status": "ok" if all_ok else "degraded",
        "uptime_seconds": round(time.time() - _START_TIME, 1),
        "version": app.version,
        "environment": os.getenv("ENVIRONMENT", "development"),
        "checks": checks,
    }


@app.get("/", include_in_schema=False)
async def root() -> JSONResponse:
    return JSONResponse({"message": "tensor_crew API — see /docs for interactive API reference."})


# ─── Auth ──────────────────────────────────────────────────────────────────────
from services.api.auth import fastapi_users, auth_backend
from services.api.schemas.user import UserRead, UserCreate

app.include_router(
    fastapi_users.get_auth_router(auth_backend),
    prefix="/api/v1/auth/jwt",
    tags=["auth"],
)
app.include_router(
    fastapi_users.get_register_router(UserRead, UserCreate),
    prefix="/api/v1/auth",
    tags=["auth"],
)

# ─── Router stubs (wired up as priorities are completed) ─────────────────────
from services.api.routers import incidents, predict, reroute, repairs
# from services.api.routers import cascade
app.include_router(incidents.router, prefix="/api/v1/incidents", tags=["incidents"])
app.include_router(predict.router,   prefix="/api/v1/predict",   tags=["predict"])
app.include_router(reroute.router,   prefix="/api/v1/reroute",   tags=["reroute"])
app.include_router(repairs.router,   prefix="/api/v1/repairs",   tags=["repairs"])
# app.include_router(cascade.router,   prefix="/api/v1/cascade",   tags=["cascade"])
