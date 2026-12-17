"""Unit tests for ApprovalService."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from workflow.application.registry.approval_service import ApprovalService
from workflow.domain.models import ApprovalStatus
from workflow.infrastructure.database.models import ApprovalRequestRow


@pytest.fixture
def mock_session() -> AsyncMock:
    """Create a mock async session."""
    session = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    return session


@pytest.fixture
def mock_user_ctx() -> MagicMock:
    """Create a mock user context."""
    ctx = MagicMock()
    ctx.owner_id = "test_owner"
    ctx.tenant_id = "test_tenant"
    return ctx


class TestApprovalServiceCreate:
    """Tests for approval request creation."""

    @pytest.mark.asyncio
    async def test_create_request_sets_pending_status(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """New approval request should have pending status."""
        # Mock settings query
        settings_result = MagicMock()
        settings_result.scalar_one_or_none.return_value = 7  # 7 days auto-deny
        mock_session.execute = AsyncMock(return_value=settings_result)

        service = ApprovalService(mock_session, mock_user_ctx)
        await service.create_request(
            run_id=str(uuid4()),
            agent_id=str(uuid4()),
            agent_version_id=str(uuid4()),
            tool_id=str(uuid4()),
            arguments={"key": "value"},
            reason="Testing tool call",
        )

        added_objects = [call.args[0] for call in mock_session.add.call_args_list]
        request = next(o for o in added_objects if isinstance(o, ApprovalRequestRow))

        assert request.status == ApprovalStatus.PENDING.value
        assert request.decided_at is None
        assert request.decided_by is None

    @pytest.mark.asyncio
    async def test_create_request_sets_auto_deny_time(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Request should have auto_deny_at set based on settings."""
        # Mock settings query to return 14 days
        settings_result = MagicMock()
        settings_result.scalar_one_or_none.return_value = 14
        mock_session.execute = AsyncMock(return_value=settings_result)

        service = ApprovalService(mock_session, mock_user_ctx)
        before = datetime.now(UTC)
        await service.create_request(
            run_id=str(uuid4()),
            agent_id=str(uuid4()),
            agent_version_id=str(uuid4()),
            tool_id=str(uuid4()),
            arguments={},
        )
        after = datetime.now(UTC)

        added_objects = [call.args[0] for call in mock_session.add.call_args_list]
        request = next(o for o in added_objects if isinstance(o, ApprovalRequestRow))

        # auto_deny_at should be ~14 days from now
        expected_min = before + timedelta(days=14)
        expected_max = after + timedelta(days=14)
        assert expected_min <= request.auto_deny_at <= expected_max


class TestApprovalServiceDecisions:
    """Tests for approve/deny functionality."""

    @pytest.mark.asyncio
    async def test_approve_updates_status(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Approving a request should update status to approved."""
        request_id = str(uuid4())
        mock_request = ApprovalRequestRow(
            id=request_id,
            owner_id="test_owner",
            tenant_id="test_tenant",
            run_id=str(uuid4()),
            agent_id=str(uuid4()),
            agent_version_id=str(uuid4()),
            tool_id=str(uuid4()),
            arguments={},
            status=ApprovalStatus.PENDING.value,
            auto_deny_at=datetime.now(UTC) + timedelta(days=7),
            created_at=datetime.now(UTC),
        )

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_request
        mock_session.execute = AsyncMock(return_value=mock_result)

        service = ApprovalService(mock_session, mock_user_ctx)
        result = await service.approve(request_id, "admin@example.com")

        assert result.status == ApprovalStatus.APPROVED.value
        assert result.decided_by == "admin@example.com"
        assert result.decided_at is not None

    @pytest.mark.asyncio
    async def test_deny_updates_status(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Denying a request should update status to denied."""
        request_id = str(uuid4())
        mock_request = ApprovalRequestRow(
            id=request_id,
            owner_id="test_owner",
            tenant_id="test_tenant",
            run_id=str(uuid4()),
            agent_id=str(uuid4()),
            agent_version_id=str(uuid4()),
            tool_id=str(uuid4()),
            arguments={},
            status=ApprovalStatus.PENDING.value,
            auto_deny_at=datetime.now(UTC) + timedelta(days=7),
            created_at=datetime.now(UTC),
        )

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_request
        mock_session.execute = AsyncMock(return_value=mock_result)

        service = ApprovalService(mock_session, mock_user_ctx)
        result = await service.deny(request_id, "admin@example.com")

        assert result.status == ApprovalStatus.DENIED.value
        assert result.decided_by == "admin@example.com"

    @pytest.mark.asyncio
    async def test_approve_non_pending_raises(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Approving a non-pending request should raise ValueError."""
        request_id = str(uuid4())
        mock_request = ApprovalRequestRow(
            id=request_id,
            owner_id="test_owner",
            tenant_id="test_tenant",
            run_id=str(uuid4()),
            agent_id=str(uuid4()),
            agent_version_id=str(uuid4()),
            tool_id=str(uuid4()),
            arguments={},
            status=ApprovalStatus.APPROVED.value,  # Already approved
            auto_deny_at=datetime.now(UTC) + timedelta(days=7),
            created_at=datetime.now(UTC),
        )

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_request
        mock_session.execute = AsyncMock(return_value=mock_result)

        service = ApprovalService(mock_session, mock_user_ctx)
        with pytest.raises(ValueError, match="not pending"):
            await service.approve(request_id, "admin@example.com")

    @pytest.mark.asyncio
    async def test_approve_not_found_raises(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Approving a non-existent request should raise ValueError."""
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_session.execute = AsyncMock(return_value=mock_result)

        service = ApprovalService(mock_session, mock_user_ctx)
        with pytest.raises(ValueError, match="not found"):
            await service.approve(str(uuid4()), "admin@example.com")


class TestApprovalServiceExpiry:
    """Tests for auto-deny expiry processing."""

    @pytest.mark.asyncio
    async def test_process_expired_returns_count(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Processing expired requests should return count of auto-denied."""
        # Mock finding 3 expired requests
        expired_requests = [
            ApprovalRequestRow(
                id=str(uuid4()),
                owner_id="test_owner",
                tenant_id="test_tenant",
                run_id=str(uuid4()),
                agent_id=str(uuid4()),
                agent_version_id=str(uuid4()),
                tool_id=str(uuid4()),
                arguments={},
                status=ApprovalStatus.PENDING.value,
                auto_deny_at=datetime.now(UTC) - timedelta(hours=1),
                created_at=datetime.now(UTC) - timedelta(days=8),
            )
            for _ in range(3)
        ]

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = expired_requests
        mock_session.execute = AsyncMock(return_value=mock_result)

        service = ApprovalService(mock_session, mock_user_ctx)
        count = await service.process_expired()

        assert count == 3

    @pytest.mark.asyncio
    async def test_process_expired_no_expired(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Processing with no expired requests should return 0."""
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_session.execute = AsyncMock(return_value=mock_result)

        service = ApprovalService(mock_session, mock_user_ctx)
        count = await service.process_expired()

        assert count == 0
