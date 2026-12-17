"""Integration tests for database migrations."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine
from testcontainers.postgres import PostgresContainer


@pytest.fixture(scope="module")
def postgres_container():
    """Start a Postgres container for the test module."""
    with PostgresContainer("postgres:16-alpine") as postgres:
        yield postgres


@pytest.fixture
async def engine(postgres_container) -> AsyncEngine:
    """Create an async engine connected to the test container."""
    # Build async URL from container
    url = postgres_container.get_connection_url()
    async_url = url.replace("postgresql://", "postgresql+asyncpg://").replace("psycopg2", "asyncpg")
    
    engine = create_async_engine(async_url)
    yield engine
    await engine.dispose()


class TestMigrations:
    """Integration tests for Alembic migrations."""

    @pytest.mark.asyncio
    async def test_migrations_up(self, postgres_container, engine: AsyncEngine) -> None:
        """Migrations can be applied (upgrade to head)."""
        import os
        from alembic import command
        from alembic.config import Config

        # Configure Alembic
        url = postgres_container.get_connection_url()
        
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", url)

        # Run migrations
        command.upgrade(alembic_cfg, "head")

        # Verify tables exist
        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' ORDER BY table_name"
            ))
            tables = [row[0] for row in result.fetchall()]

        expected_tables = [
            "alembic_version",
            "audit_log",
            "feedback",
            "outbox",
            "runs",
            "settings",
            "threads",
        ]
        for table in expected_tables:
            assert table in tables, f"Table {table} not found"

    @pytest.mark.asyncio
    async def test_migrations_down(self, postgres_container, engine: AsyncEngine) -> None:
        """Migrations can be rolled back (downgrade to base)."""
        from alembic import command
        from alembic.config import Config

        url = postgres_container.get_connection_url()
        
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", url)

        # First upgrade
        command.upgrade(alembic_cfg, "head")

        # Then downgrade
        command.downgrade(alembic_cfg, "base")

        # Verify tables are gone
        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name != 'alembic_version'"
            ))
            tables = [row[0] for row in result.fetchall()]

        assert len(tables) == 0, f"Tables still exist: {tables}"

    @pytest.mark.asyncio
    async def test_default_settings_row_created(self, postgres_container, engine: AsyncEngine) -> None:
        """Migration creates default global settings row."""
        from alembic import command
        from alembic.config import Config

        url = postgres_container.get_connection_url()
        
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", url)

        command.upgrade(alembic_cfg, "head")

        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT scope, owner_id, tenant_id FROM settings"
            ))
            rows = result.fetchall()

        assert len(rows) == 1
        assert rows[0][0] == "global"
        assert rows[0][1] == "owner_default"
        assert rows[0][2] == "tenant_default"

    @pytest.mark.asyncio
    async def test_audit_log_has_bigserial(self, postgres_container, engine: AsyncEngine) -> None:
        """audit_log.id is BIGSERIAL for monotonic sequences."""
        from alembic import command
        from alembic.config import Config

        url = postgres_container.get_connection_url()
        
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", url)

        command.upgrade(alembic_cfg, "head")

        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT column_default FROM information_schema.columns "
                "WHERE table_name = 'audit_log' AND column_name = 'id'"
            ))
            row = result.fetchone()

        assert row is not None
        assert "audit_log_id_seq" in row[0]

    @pytest.mark.asyncio
    async def test_all_tables_have_tenant_id(self, postgres_container, engine: AsyncEngine) -> None:
        """All data tables have tenant_id column with default."""
        from alembic import command
        from alembic.config import Config

        url = postgres_container.get_connection_url()
        
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", url)

        command.upgrade(alembic_cfg, "head")

        data_tables = ["threads", "runs", "feedback", "audit_log", "outbox", "settings"]

        async with engine.connect() as conn:
            for table in data_tables:
                result = await conn.execute(text(
                    f"SELECT column_name, column_default FROM information_schema.columns "
                    f"WHERE table_name = '{table}' AND column_name = 'tenant_id'"
                ))
                row = result.fetchone()

                assert row is not None, f"tenant_id column missing from {table}"
                assert "tenant_default" in row[1], f"tenant_id default missing from {table}"
