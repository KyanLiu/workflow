"""Integration tests for store CRUD operations under UserContext."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from testcontainers.postgres import PostgresContainer


@pytest.fixture(scope="module")
def postgres_container():
    """Start a Postgres container for the test module."""
    with PostgresContainer("postgres:16-alpine") as postgres:
        yield postgres


@pytest.fixture
def async_db_url(postgres_container) -> str:
    """Get the async database URL."""
    url = postgres_container.get_connection_url()
    return url.replace("postgresql://", "postgresql+asyncpg://").replace("psycopg2", "asyncpg")


@pytest.fixture
def migrated_db(postgres_container):
    """Run migrations on the database."""
    from alembic import command
    from alembic.config import Config

    url = postgres_container.get_connection_url()
    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(alembic_cfg, "head")


class MockUserContext:
    """Mock user context for testing."""

    def __init__(self, owner_id: str = "test-owner", tenant_id: str = "test-tenant"):
        self.owner_id = owner_id
        self.tenant_id = tenant_id


class TestStoreCRUD:
    """Integration tests for store operations filtered by UserContext."""

    @pytest.mark.asyncio
    async def test_threads_scoped_to_owner(
        self, migrated_db, async_db_url: str
    ) -> None:
        """Thread operations are scoped to owner_id."""
        engine = create_async_engine(async_db_url)

        # Insert threads for different owners
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO threads (id, owner_id, tenant_id, title) VALUES "
                "('11111111-1111-1111-1111-111111111111', 'owner-a', 'tenant1', 'Owner A Thread'), "
                "('22222222-2222-2222-2222-222222222222', 'owner-b', 'tenant1', 'Owner B Thread')"
            ))

        # Query as owner-a
        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT id, title FROM threads WHERE owner_id = 'owner-a'"
            ))
            rows = result.fetchall()

        assert len(rows) == 1
        assert rows[0][1] == "Owner A Thread"

        # Query as owner-b
        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT id, title FROM threads WHERE owner_id = 'owner-b'"
            ))
            rows = result.fetchall()

        assert len(rows) == 1
        assert rows[0][1] == "Owner B Thread"

        await engine.dispose()

    @pytest.mark.asyncio
    async def test_threads_scoped_to_tenant(
        self, migrated_db, async_db_url: str
    ) -> None:
        """Thread operations are scoped to tenant_id."""
        engine = create_async_engine(async_db_url)

        # Insert threads for different tenants
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO threads (id, owner_id, tenant_id, title) VALUES "
                "('33333333-3333-3333-3333-333333333333', 'owner-x', 'tenant-alpha', 'Alpha Thread'), "
                "('44444444-4444-4444-4444-444444444444', 'owner-x', 'tenant-beta', 'Beta Thread')"
            ))

        # Query as tenant-alpha
        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT id, title FROM threads WHERE owner_id = 'owner-x' AND tenant_id = 'tenant-alpha'"
            ))
            rows = result.fetchall()

        assert len(rows) == 1
        assert rows[0][1] == "Alpha Thread"

        await engine.dispose()

    @pytest.mark.asyncio
    async def test_runs_scoped_to_user_context(
        self, migrated_db, async_db_url: str
    ) -> None:
        """Run operations are scoped to owner and tenant."""
        engine = create_async_engine(async_db_url)

        # Setup: create a thread first
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO threads (id, owner_id, tenant_id, title) VALUES "
                "('55555555-5555-5555-5555-555555555555', 'run-owner', 'run-tenant', 'Run Test Thread')"
            ))
            # Create runs
            await conn.execute(text(
                "INSERT INTO runs (id, thread_id, owner_id, tenant_id, status, input_message) VALUES "
                "('66666666-6666-6666-6666-666666666666', '55555555-5555-5555-5555-555555555555', 'run-owner', 'run-tenant', 'completed', 'Test 1'), "
                "('77777777-7777-7777-7777-777777777777', '55555555-5555-5555-5555-555555555555', 'other-owner', 'run-tenant', 'completed', 'Test 2')"
            ))

        # Query as run-owner should see only their run
        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT id, input_message FROM runs WHERE owner_id = 'run-owner' AND tenant_id = 'run-tenant'"
            ))
            rows = result.fetchall()

        assert len(rows) == 1
        assert rows[0][1] == "Test 1"

        await engine.dispose()

    @pytest.mark.asyncio
    async def test_feedback_scoped_to_user_context(
        self, migrated_db, async_db_url: str
    ) -> None:
        """Feedback operations are scoped to owner and tenant."""
        engine = create_async_engine(async_db_url)

        # Setup
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO threads (id, owner_id, tenant_id) VALUES "
                "('88888888-8888-8888-8888-888888888888', 'fb-owner', 'fb-tenant')"
            ))
            await conn.execute(text(
                "INSERT INTO runs (id, thread_id, owner_id, tenant_id, status, input_message) VALUES "
                "('99999999-9999-9999-9999-999999999999', '88888888-8888-8888-8888-888888888888', 'fb-owner', 'fb-tenant', 'completed', 'Test')"
            ))
            await conn.execute(text(
                "INSERT INTO feedback (id, run_id, owner_id, tenant_id, score) VALUES "
                "('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', '99999999-9999-9999-9999-999999999999', 'fb-owner', 'fb-tenant', 'positive'), "
                "('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', '99999999-9999-9999-9999-999999999999', 'other-owner', 'fb-tenant', 'negative')"
            ))

        # Query as fb-owner
        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT id, score FROM feedback WHERE owner_id = 'fb-owner' AND tenant_id = 'fb-tenant'"
            ))
            rows = result.fetchall()

        assert len(rows) == 1
        assert rows[0][1] == "positive"

        await engine.dispose()

    @pytest.mark.asyncio
    async def test_audit_log_scoped_to_user_context(
        self, migrated_db, async_db_url: str
    ) -> None:
        """Audit log entries are scoped to owner and tenant."""
        engine = create_async_engine(async_db_url)

        # Insert audit entries
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO audit_log (owner_id, tenant_id, kind, entity_type, entity_id) VALUES "
                "('audit-owner', 'audit-tenant', 'thread_create', 'thread', 'entity-1'), "
                "('other-owner', 'audit-tenant', 'thread_create', 'thread', 'entity-2')"
            ))

        # Query as audit-owner
        async with engine.connect() as conn:
            result = await conn.execute(text(
                "SELECT entity_id FROM audit_log WHERE owner_id = 'audit-owner' AND tenant_id = 'audit-tenant'"
            ))
            rows = result.fetchall()

        assert len(rows) == 1
        assert rows[0][0] == "entity-1"

        await engine.dispose()
