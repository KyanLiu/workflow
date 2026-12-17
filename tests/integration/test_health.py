"""Integration tests for health endpoint."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.postgres import PostgresContainer


@pytest.fixture(scope="module")
def postgres_container():
    """Start a Postgres container for the test module."""
    with PostgresContainer("postgres:16-alpine") as postgres:
        yield postgres


@pytest.fixture
def configured_app(postgres_container):
    """Create app configured with test database."""
    import os
    
    # Parse container URL
    url = postgres_container.get_connection_url()
    # Extract components
    # Format: postgresql://user:pass@host:port/db
    from urllib.parse import urlparse
    parsed = urlparse(url)
    
    os.environ["WF_DB_HOST"] = parsed.hostname
    os.environ["WF_DB_PORT"] = str(parsed.port)
    os.environ["WF_DB_USER"] = parsed.username
    os.environ["WF_DB_PASSWORD"] = parsed.password
    os.environ["WF_DB_NAME"] = parsed.path.lstrip("/")
    
    # Run migrations first
    from alembic import command
    from alembic.config import Config
    
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(alembic_cfg, "head")
    
    # Clear settings cache
    from workflow.infrastructure.config import get_settings
    get_settings.cache_clear()
    
    # Create app
    from workflow.api.app import create_app
    app = create_app()
    
    yield app
    
    # Cleanup env vars
    for key in ["WF_DB_HOST", "WF_DB_PORT", "WF_DB_USER", "WF_DB_PASSWORD", "WF_DB_NAME"]:
        os.environ.pop(key, None)
    get_settings.cache_clear()


class TestHealthEndpoint:
    """Integration tests for /_/health endpoint."""

    def test_health_returns_ok_with_database(self, configured_app) -> None:
        """/_/health returns ok status with database check."""
        with TestClient(configured_app) as client:
            response = client.get("/_/health")

        assert response.status_code == 200
        data = response.json()
        
        assert data["status"] == "ok"
        assert "timestamp" in data
        assert data["version"] == "0.1.0"
        assert data["checks"]["database"]["status"] == "ok"
        assert data["checks"]["tracer"]["status"] == "ok"

    def test_status_returns_ok(self, configured_app) -> None:
        """/_/status returns simple ok."""
        with TestClient(configured_app) as client:
            response = client.get("/_/status")

        assert response.status_code == 200
        data = response.json()
        
        assert data["status"] == "ok"
        assert "timestamp" in data

    def test_health_includes_tracer_type(self, configured_app) -> None:
        """/_/health includes tracer type (NoopTracer by default)."""
        with TestClient(configured_app) as client:
            response = client.get("/_/health")

        data = response.json()
        assert data["checks"]["tracer"]["type"] == "NoopTracer"
