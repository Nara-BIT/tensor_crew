"""
tests/api/test_incidents.py

Integration tests for POST /incidents and GET /incidents
using httpx AsyncClient against a test SQLite database.
"""
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

# ── Patch the database BEFORE importing the app ──────────────────────────────
import os
os.environ.setdefault("JWT_SECRET", "test-secret-key")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test_incidents.db")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379")
os.environ.setdefault("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092")
os.environ.setdefault("NEO4J_URI", "bolt://localhost:7687")
os.environ.setdefault("NEO4J_PASSWORD", "test")

from services.api.database import Base, AsyncSessionLocal
import services.api.database as db_module

TEST_DB_URL = "sqlite+aiosqlite:///./test_incidents.db"
test_engine = create_async_engine(TEST_DB_URL, echo=False)
TestSessionLocal = async_sessionmaker(bind=test_engine, expire_on_commit=False)

# Monkey-patch the database module for tests
db_module.engine = test_engine
db_module.AsyncSessionLocal = TestSessionLocal

from services.api.main import app
from services.api.models import User
from services.api.auth import get_async_session
import bcrypt as _bcrypt


def _hash_password(password: str) -> str:
    return _bcrypt.hashpw(password.encode("utf-8"), _bcrypt.gensalt()).decode("utf-8")


# Override the session dependency
async def override_get_async_session():
    async with TestSessionLocal() as session:
        yield session

app.dependency_overrides[get_async_session] = override_get_async_session


@pytest_asyncio.fixture(autouse=True)
async def setup_db():
    """Create tables before each test, drop after."""
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Seed a test user
    async with TestSessionLocal() as session:
        user = User(
            id=1,
            email="test@tensorcrew.dev",
            hashed_password=_hash_password("testpass123"),
            is_active=True,
            is_superuser=False,
            is_verified=True,
            role="AUTHORITY",
            full_name="Test Authority",
        )
        session.add(user)
        await session.commit()

    yield

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await test_engine.dispose()

    # Cleanup file
    import pathlib
    try:
        pathlib.Path("test_incidents.db").unlink(missing_ok=True)
    except PermissionError:
        pass  # File still locked on Windows — CI cleans up automatically


@pytest_asyncio.fixture
async def auth_headers():
    """Get a JWT token for the test user."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/api/v1/auth/jwt/login", data={
            "username": "test@tensorcrew.dev",
            "password": "testpass123",
        })
        if resp.status_code == 200:
            token = resp.json()["access_token"]
            return {"Authorization": f"Bearer {token}"}
        # Fallback: skip auth in tests if login fails
        return {}


@pytest.mark.asyncio
class TestIncidentsAPI:

    async def test_create_incident(self, auth_headers):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.post("/api/v1/incidents", json={
                "type": "pothole",
                "severity": 0.7,
                "description": "Large pothole on Main St",
                "lat": 40.7128,
                "lon": -74.0060,
            }, headers=auth_headers)
            assert resp.status_code == 201
            data = resp.json()
            assert data["type"] == "pothole"
            assert data["severity"] == 0.7
            assert data["status"] == "open"
            assert data["id"] is not None

    async def test_get_incidents_paginated(self, auth_headers):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            # Create 3 incidents
            for i in range(3):
                await ac.post("/api/v1/incidents", json={
                    "type": "waterlogging",
                    "severity": 0.3 + i * 0.2,
                    "lat": 40.71 + i * 0.001,
                    "lon": -74.00,
                }, headers=auth_headers)

            resp = await ac.get("/api/v1/incidents?size=2&page=1", headers=auth_headers)
            assert resp.status_code == 200
            data = resp.json()
            assert data["total"] == 3
            assert len(data["items"]) == 2
            assert data["page"] == 1
            assert data["size"] == 2

    async def test_get_incidents_filter_by_severity(self, auth_headers):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            await ac.post("/api/v1/incidents", json={"type": "pothole", "severity": 0.2, "lat": 40.71, "lon": -74.0}, headers=auth_headers)
            await ac.post("/api/v1/incidents", json={"type": "accident", "severity": 0.9, "lat": 40.72, "lon": -74.0}, headers=auth_headers)

            resp = await ac.get("/api/v1/incidents?severity_min=0.5", headers=auth_headers)
            assert resp.status_code == 200
            data = resp.json()
            assert all(item["severity"] >= 0.5 for item in data["items"])

    async def test_patch_incident_status(self, auth_headers):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            create_resp = await ac.post("/api/v1/incidents", json={
                "type": "accident", "severity": 0.8, "lat": 40.71, "lon": -74.0,
            }, headers=auth_headers)
            inc_id = create_resp.json()["id"]

            patch_resp = await ac.patch(f"/api/v1/incidents/{inc_id}/status", json={
                "status": "resolved",
            }, headers=auth_headers)
            assert patch_resp.status_code == 200
            assert patch_resp.json()["status"] == "resolved"
            assert patch_resp.json()["resolved_at"] is not None

    async def test_get_nonexistent_incident_patch(self, auth_headers):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.patch("/api/v1/incidents/9999/status", json={"status": "resolved"}, headers=auth_headers)
            assert resp.status_code == 404
