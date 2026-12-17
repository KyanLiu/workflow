"""Integration tests for LangGraph checkpointer."""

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
def db_url(postgres_container) -> str:
    """Get the database URL."""
    return postgres_container.get_connection_url()


@pytest.fixture
def async_db_url(db_url) -> str:
    """Get the async database URL."""
    return db_url.replace("postgresql://", "postgresql+asyncpg://").replace("psycopg2", "asyncpg")


@pytest.fixture
def migrated_db(db_url):
    """Run migrations on the database."""
    from alembic import command
    from alembic.config import Config

    alembic_cfg = Config("alembic.ini")
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(alembic_cfg, "head")
    
    return db_url


class TestCheckpointerRoundtrip:
    """Integration tests for AsyncPostgresSaver checkpointer."""

    @pytest.mark.asyncio
    async def test_checkpointer_setup(self, postgres_container, async_db_url: str) -> None:
        """Checkpointer can be set up with Postgres."""
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

        # Build connection string for langgraph
        url = postgres_container.get_connection_url()
        # langgraph uses psycopg (v3) connection string
        conn_str = url.replace("psycopg2", "")
        
        async with AsyncPostgresSaver.from_conn_string(conn_str) as checkpointer:
            # Setup creates the checkpoint tables
            await checkpointer.setup()

    @pytest.mark.asyncio
    async def test_checkpointer_put_get_roundtrip(self, postgres_container) -> None:
        """Checkpointer can store and retrieve checkpoints."""
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from langgraph.checkpoint.base import Checkpoint, CheckpointMetadata

        url = postgres_container.get_connection_url()
        conn_str = url.replace("psycopg2", "")
        
        async with AsyncPostgresSaver.from_conn_string(conn_str) as checkpointer:
            await checkpointer.setup()

            # Create a checkpoint
            config = {"configurable": {"thread_id": "test-thread-1"}}
            checkpoint = Checkpoint(
                v=1,
                id="checkpoint-1",
                ts="2024-01-01T00:00:00Z",
                channel_values={"messages": [{"role": "user", "content": "Hello"}]},
                channel_versions={"messages": 1},
                versions_seen={},
            )
            metadata = CheckpointMetadata()

            # Put checkpoint
            result = await checkpointer.aput(config, checkpoint, metadata, {})
            assert result is not None

            # Get checkpoint
            retrieved = await checkpointer.aget(config)
            assert retrieved is not None
            assert retrieved.checkpoint["id"] == "checkpoint-1"

    @pytest.mark.asyncio
    async def test_checkpointer_multiple_threads(self, postgres_container) -> None:
        """Checkpointer isolates state between threads."""
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from langgraph.checkpoint.base import Checkpoint, CheckpointMetadata

        url = postgres_container.get_connection_url()
        conn_str = url.replace("psycopg2", "")
        
        async with AsyncPostgresSaver.from_conn_string(conn_str) as checkpointer:
            await checkpointer.setup()

            # Create checkpoints for two threads
            config1 = {"configurable": {"thread_id": "thread-a"}}
            config2 = {"configurable": {"thread_id": "thread-b"}}

            checkpoint1 = Checkpoint(
                v=1,
                id="cp-a",
                ts="2024-01-01T00:00:00Z",
                channel_values={"messages": [{"content": "Thread A"}]},
                channel_versions={"messages": 1},
                versions_seen={},
            )
            checkpoint2 = Checkpoint(
                v=1,
                id="cp-b",
                ts="2024-01-01T00:00:00Z",
                channel_values={"messages": [{"content": "Thread B"}]},
                channel_versions={"messages": 1},
                versions_seen={},
            )

            await checkpointer.aput(config1, checkpoint1, CheckpointMetadata(), {})
            await checkpointer.aput(config2, checkpoint2, CheckpointMetadata(), {})

            # Retrieve and verify isolation
            retrieved1 = await checkpointer.aget(config1)
            retrieved2 = await checkpointer.aget(config2)

            assert retrieved1.checkpoint["id"] == "cp-a"
            assert retrieved2.checkpoint["id"] == "cp-b"
            assert retrieved1.checkpoint["channel_values"]["messages"][0]["content"] == "Thread A"
            assert retrieved2.checkpoint["channel_values"]["messages"][0]["content"] == "Thread B"
