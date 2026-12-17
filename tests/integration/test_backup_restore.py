"""Integration tests for backup and restore CLI commands."""

from __future__ import annotations

import json
import os
import tarfile
import tempfile
from pathlib import Path

import pytest
import zstandard as zstd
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


class TestBackupRestore:
    """Integration tests for wf backup and wf restore."""

    @pytest.mark.asyncio
    async def test_backup_creates_valid_archive(
        self, migrated_db: str, async_db_url: str
    ) -> None:
        """wf backup creates a valid zstd-compressed tar archive."""
        from argparse import Namespace
        from workflow.cli.commands.backup import run_backup

        # Insert some test data
        engine = create_async_engine(async_db_url)
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO threads (id, title) VALUES "
                "('11111111-1111-1111-1111-111111111111', 'Thread 1'), "
                "('22222222-2222-2222-2222-222222222222', 'Thread 2')"
            ))
        await engine.dispose()

        # Run backup
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = os.path.join(tmpdir, "backup.tar.zst")
            args = Namespace(output=output_path, db_url=async_db_url)
            
            result = await run_backup(args)
            assert result == 0

            # Verify file exists
            assert os.path.exists(output_path)

            # Verify it's a valid zstd archive
            with open(output_path, "rb") as f:
                compressed = f.read()

            dctx = zstd.ZstdDecompressor()
            tar_data = dctx.decompress(compressed)

            # Verify it's a valid tar
            import io
            tar_buffer = io.BytesIO(tar_data)
            with tarfile.open(fileobj=tar_buffer, mode="r") as tar:
                names = tar.getnames()
                
                assert "metadata.json" in names
                assert "tables/threads.jsonl" in names
                assert "tables/settings.jsonl" in names

                # Check metadata
                metadata_file = tar.extractfile("metadata.json")
                metadata = json.loads(metadata_file.read().decode())
                assert "created_at" in metadata
                assert "version" in metadata
                assert "threads" in metadata["tables"]

    @pytest.mark.asyncio
    async def test_restore_recovers_data(
        self, postgres_container, async_db_url: str
    ) -> None:
        """wf restore recovers data from backup."""
        from argparse import Namespace
        from alembic import command
        from alembic.config import Config
        from workflow.cli.commands.backup import run_backup
        from workflow.cli.commands.restore import run_restore

        # Fresh migration
        db_url = postgres_container.get_connection_url()
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)
        command.downgrade(alembic_cfg, "base")
        command.upgrade(alembic_cfg, "head")

        engine = create_async_engine(async_db_url)

        # Insert data
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO threads (id, title) VALUES "
                "('aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa', 'Original Thread')"
            ))
            await conn.execute(text(
                "INSERT INTO audit_log (owner_id, tenant_id, kind, entity_type, entity_id) VALUES "
                "('owner_default', 'tenant_default', 'thread_create', 'thread', 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa')"
            ))

        # Create backup
        with tempfile.TemporaryDirectory() as tmpdir:
            backup_path = os.path.join(tmpdir, "backup.tar.zst")
            args = Namespace(output=backup_path, db_url=async_db_url)
            await run_backup(args)

            # Clear data
            async with engine.begin() as conn:
                await conn.execute(text("TRUNCATE threads CASCADE"))
                await conn.execute(text("TRUNCATE audit_log CASCADE"))

            # Verify data is gone
            async with engine.connect() as conn:
                result = await conn.execute(text("SELECT COUNT(*) FROM threads"))
                assert result.scalar() == 0

            # Restore
            args = Namespace(input=backup_path, db_url=async_db_url, force=True)
            result = await run_restore(args)
            assert result == 0

            # Verify data is back
            async with engine.connect() as conn:
                result = await conn.execute(text("SELECT title FROM threads"))
                rows = result.fetchall()
                assert len(rows) == 1
                assert rows[0][0] == "Original Thread"

                result = await conn.execute(text("SELECT kind FROM audit_log"))
                rows = result.fetchall()
                assert len(rows) >= 1

        await engine.dispose()

    @pytest.mark.asyncio
    async def test_backup_restore_roundtrip(
        self, postgres_container, async_db_url: str
    ) -> None:
        """Full backup/restore roundtrip preserves data integrity."""
        from argparse import Namespace
        from alembic import command
        from alembic.config import Config
        from workflow.cli.commands.backup import run_backup
        from workflow.cli.commands.restore import run_restore

        # Fresh migration
        db_url = postgres_container.get_connection_url()
        alembic_cfg = Config("alembic.ini")
        alembic_cfg.set_main_option("sqlalchemy.url", db_url)
        command.downgrade(alembic_cfg, "base")
        command.upgrade(alembic_cfg, "head")

        engine = create_async_engine(async_db_url)

        # Insert comprehensive test data
        async with engine.begin() as conn:
            # Thread
            await conn.execute(text(
                "INSERT INTO threads (id, owner_id, tenant_id, title, metadata) VALUES "
                "('bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 'user1', 'tenant1', 'Test', '{\"key\": \"value\"}')"
            ))
            # Run
            await conn.execute(text(
                "INSERT INTO runs (id, thread_id, owner_id, tenant_id, status, input_message, cost_usd) VALUES "
                "('cccccccc-cccc-cccc-cccc-cccccccccccc', 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', 'user1', 'tenant1', 'completed', 'Hello', 0.001)"
            ))
            # Feedback
            await conn.execute(text(
                "INSERT INTO feedback (id, run_id, owner_id, tenant_id, score) VALUES "
                "('dddddddd-dddd-dddd-dddd-dddddddddddd', 'cccccccc-cccc-cccc-cccc-cccccccccccc', 'user1', 'tenant1', 'positive')"
            ))
            # Audit log
            await conn.execute(text(
                "INSERT INTO audit_log (owner_id, tenant_id, kind, entity_type, entity_id, payload) VALUES "
                "('user1', 'tenant1', 'thread_create', 'thread', 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb', '{}')"
            ))

        with tempfile.TemporaryDirectory() as tmpdir:
            backup_path = os.path.join(tmpdir, "roundtrip.tar.zst")
            
            # Backup
            await run_backup(Namespace(output=backup_path, db_url=async_db_url))

            # Clear everything
            async with engine.begin() as conn:
                await conn.execute(text("SET session_replication_role = 'replica'"))
                await conn.execute(text("TRUNCATE feedback CASCADE"))
                await conn.execute(text("TRUNCATE runs CASCADE"))
                await conn.execute(text("TRUNCATE threads CASCADE"))
                await conn.execute(text("TRUNCATE audit_log CASCADE"))
                await conn.execute(text("SET session_replication_role = 'origin'"))

            # Restore
            await run_restore(Namespace(input=backup_path, db_url=async_db_url, force=True))

            # Verify all data restored
            async with engine.connect() as conn:
                # Check thread
                result = await conn.execute(text(
                    "SELECT title, owner_id, tenant_id FROM threads WHERE id = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'"
                ))
                row = result.fetchone()
                assert row[0] == "Test"
                assert row[1] == "user1"
                assert row[2] == "tenant1"

                # Check run
                result = await conn.execute(text(
                    "SELECT status, cost_usd FROM runs WHERE id = 'cccccccc-cccc-cccc-cccc-cccccccccccc'"
                ))
                row = result.fetchone()
                assert row[0] == "completed"
                assert row[1] == pytest.approx(0.001)

                # Check feedback
                result = await conn.execute(text(
                    "SELECT score FROM feedback WHERE id = 'dddddddd-dddd-dddd-dddd-dddddddddddd'"
                ))
                row = result.fetchone()
                assert row[0] == "positive"

                # Check audit log
                result = await conn.execute(text(
                    "SELECT kind FROM audit_log WHERE entity_id = 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'"
                ))
                row = result.fetchone()
                assert row[0] == "thread_create"

        await engine.dispose()
