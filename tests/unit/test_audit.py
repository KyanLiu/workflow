"""Unit tests for audit writer monotonicity and outbox coupling."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from workflow.application.audit import AuditWriter
from workflow.domain.models import AuditKind


class MockUserContext:
    """Mock user context for testing."""

    owner_id = "test-owner"
    tenant_id = "test-tenant"


class TestAuditWriter:
    """Tests for AuditWriter monotonicity and outbox coupling."""

    @pytest.fixture
    def mock_session(self) -> AsyncMock:
        """Create a mock async session."""
        session = AsyncMock()
        session.add = MagicMock()
        session.flush = AsyncMock()
        return session

    @pytest.fixture
    def user_ctx(self) -> MockUserContext:
        """Create a mock user context."""
        return MockUserContext()

    @pytest.mark.asyncio
    async def test_write_creates_audit_entry(
        self, mock_session: AsyncMock, user_ctx: MockUserContext
    ) -> None:
        """write() creates an audit log entry."""
        writer = AuditWriter(mock_session)

        # Mock the AuditLogRow to capture what's added
        with patch("workflow.application.audit.AuditLogRow") as MockRow:
            mock_row = MagicMock()
            mock_row.id = 1
            MockRow.return_value = mock_row

            await writer.write(
                user_ctx,
                AuditKind.THREAD_CREATE,
                "thread",
                "thread-123",
                {"title": "Test Thread"},
            )

            # Verify row was created with correct values
            MockRow.assert_called_once()
            call_kwargs = MockRow.call_args.kwargs
            assert call_kwargs["owner_id"] == "test-owner"
            assert call_kwargs["tenant_id"] == "test-tenant"
            assert call_kwargs["kind"] == "thread_create"
            assert call_kwargs["entity_type"] == "thread"
            assert call_kwargs["entity_id"] == "thread-123"
            assert call_kwargs["payload"] == {"title": "Test Thread"}

            # Verify session.add was called
            mock_session.add.assert_called()
            mock_session.flush.assert_called()

    @pytest.mark.asyncio
    async def test_write_with_outbox_creates_both_entries(
        self, mock_session: AsyncMock, user_ctx: MockUserContext
    ) -> None:
        """write() with outbox_event_type creates both audit and outbox entries."""
        writer = AuditWriter(mock_session)

        with patch("workflow.application.audit.AuditLogRow") as MockAuditRow, \
             patch("workflow.application.audit.OutboxRow") as MockOutboxRow:
            mock_audit = MagicMock()
            mock_audit.id = 42
            MockAuditRow.return_value = mock_audit

            mock_outbox = MagicMock()
            MockOutboxRow.return_value = mock_outbox

            result = await writer.write(
                user_ctx,
                AuditKind.RUN_START,
                "run",
                "run-456",
                {"thread_id": "thread-123"},
                outbox_event_type="run.started",
            )

            # Verify both rows created
            assert MockAuditRow.called
            assert MockOutboxRow.called

            # Verify outbox links to audit
            outbox_kwargs = MockOutboxRow.call_args.kwargs
            assert outbox_kwargs["event_type"] == "run.started"
            assert outbox_kwargs["audit_log_id"] == 42

            # Verify payload includes audit info
            assert outbox_kwargs["payload"]["audit_log_id"] == 42
            assert outbox_kwargs["payload"]["kind"] == "run_start"

    @pytest.mark.asyncio
    async def test_write_returns_audit_id(
        self, mock_session: AsyncMock, user_ctx: MockUserContext
    ) -> None:
        """write() returns the audit entry's sequence ID."""
        writer = AuditWriter(mock_session)

        with patch("workflow.application.audit.AuditLogRow") as MockRow:
            mock_row = MagicMock()
            mock_row.id = 99
            MockRow.return_value = mock_row

            result = await writer.write(
                user_ctx,
                AuditKind.FEEDBACK_CREATE,
                "feedback",
                "fb-789",
            )

            assert result == 99

    @pytest.mark.asyncio
    async def test_write_uses_lock_for_monotonicity(
        self, mock_session: AsyncMock, user_ctx: MockUserContext
    ) -> None:
        """write() uses a lock to ensure monotonic ordering."""
        writer = AuditWriter(mock_session)

        # The writer should have a lock
        assert hasattr(writer, "_lock")
        assert writer._lock is not None

        with patch("workflow.application.audit.AuditLogRow") as MockRow:
            mock_row = MagicMock()
            mock_row.id = 1
            MockRow.return_value = mock_row

            # Multiple concurrent writes should still work
            await writer.write(user_ctx, AuditKind.THREAD_CREATE, "thread", "t1")
            await writer.write(user_ctx, AuditKind.THREAD_CREATE, "thread", "t2")

            assert MockRow.call_count == 2

    @pytest.mark.asyncio
    async def test_write_empty_payload_defaults_to_empty_dict(
        self, mock_session: AsyncMock, user_ctx: MockUserContext
    ) -> None:
        """write() with no payload uses empty dict."""
        writer = AuditWriter(mock_session)

        with patch("workflow.application.audit.AuditLogRow") as MockRow:
            mock_row = MagicMock()
            mock_row.id = 1
            MockRow.return_value = mock_row

            await writer.write(
                user_ctx,
                AuditKind.BACKUP_CREATE,
                "backup",
                "backup-001",
            )

            call_kwargs = MockRow.call_args.kwargs
            assert call_kwargs["payload"] == {}

    @pytest.mark.asyncio
    async def test_get_latest_sequence(
        self, mock_session: AsyncMock
    ) -> None:
        """get_latest_sequence() returns max audit log ID."""
        writer = AuditWriter(mock_session)

        # Mock the query result
        mock_result = MagicMock()
        mock_result.scalar.return_value = 150
        mock_session.execute.return_value = mock_result

        result = await writer.get_latest_sequence()

        assert result == 150
        mock_session.execute.assert_called_once()

    @pytest.mark.asyncio
    async def test_verify_monotonicity_when_empty(
        self, mock_session: AsyncMock
    ) -> None:
        """verify_monotonicity() returns True for expected_next=1 when empty."""
        writer = AuditWriter(mock_session)

        # Mock empty table
        mock_result = MagicMock()
        mock_result.scalar.return_value = None
        mock_session.execute.return_value = mock_result

        result = await writer.verify_monotonicity(expected_next=1)
        assert result is True

        result = await writer.verify_monotonicity(expected_next=2)
        assert result is False

    @pytest.mark.asyncio
    async def test_verify_monotonicity_with_existing_rows(
        self, mock_session: AsyncMock
    ) -> None:
        """verify_monotonicity() checks against latest ID."""
        writer = AuditWriter(mock_session)

        # Mock table with max ID = 100
        mock_result = MagicMock()
        mock_result.scalar.return_value = 100
        mock_session.execute.return_value = mock_result

        result = await writer.verify_monotonicity(expected_next=101)
        assert result is True

        mock_result.scalar.return_value = 100
        result = await writer.verify_monotonicity(expected_next=102)
        assert result is False
