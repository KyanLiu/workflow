"""Unit tests for AgentService."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from workflow.application.registry.agent_service import AgentService
from workflow.infrastructure.database.models import AgentRow, AgentVersionRow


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


@pytest.fixture
def agent_service(mock_session: AsyncMock, mock_user_ctx: MagicMock) -> AgentService:
    """Create an AgentService with mocked dependencies."""
    return AgentService(mock_session, mock_user_ctx)


class TestAgentServiceCreate:
    """Tests for agent creation."""

    @pytest.mark.asyncio
    async def test_create_agent_adds_agent_and_version(
        self,
        agent_service: AgentService,
        mock_session: AsyncMock,
    ) -> None:
        """Creating an agent should add both agent and version rows."""
        await agent_service.create_agent(
            name="test-agent",
            system_prompt="You are a test agent.",
            model="gpt-4",
        )

        # Should add agent, version, audit, and outbox
        assert mock_session.add.call_count >= 2  # At least agent and version
        added_objects = [call.args[0] for call in mock_session.add.call_args_list]

        agent = next(o for o in added_objects if isinstance(o, AgentRow))
        version = next(o for o in added_objects if isinstance(o, AgentVersionRow))

        assert agent.name == "test-agent"
        assert agent.active_version_id == version.id
        assert version.version == 1
        assert version.system_prompt == "You are a test agent."
        assert version.model == "gpt-4"

    @pytest.mark.asyncio
    async def test_create_agent_sets_owner_tenant(
        self,
        agent_service: AgentService,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Agent and version should inherit owner/tenant from context."""
        await agent_service.create_agent(
            name="test-agent",
            system_prompt="prompt",
            model="gpt-4",
        )

        added_objects = [call.args[0] for call in mock_session.add.call_args_list]
        agent = next(o for o in added_objects if isinstance(o, AgentRow))
        version = next(o for o in added_objects if isinstance(o, AgentVersionRow))

        assert agent.owner_id == mock_user_ctx.owner_id
        assert agent.tenant_id == mock_user_ctx.tenant_id
        assert version.owner_id == mock_user_ctx.owner_id
        assert version.tenant_id == mock_user_ctx.tenant_id


class TestAgentServiceVersioning:
    """Tests for agent versioning."""

    @pytest.mark.asyncio
    async def test_save_version_increments_version_number(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Saving a new version should increment the version number."""
        agent_id = str(uuid4())

        # Mock existing agent
        mock_agent = AgentRow(
            id=agent_id,
            owner_id="test_owner",
            tenant_id="test_tenant",
            name="test-agent",
            active_version_id=str(uuid4()),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

        # Create results for each query
        agent_result = MagicMock()
        agent_result.scalar_one_or_none.return_value = mock_agent

        version_result = MagicMock()
        version_result.scalar.return_value = 2  # Current max version

        # Set up execute to return different results
        mock_session.execute = AsyncMock(side_effect=[agent_result, version_result])

        service = AgentService(mock_session, mock_user_ctx)
        await service.save_version(
            agent_id=agent_id,
            system_prompt="Updated prompt",
            model="gpt-4-turbo",
        )

        # Find the new version that was added
        added_objects = [call.args[0] for call in mock_session.add.call_args_list]
        new_version = next(
            (o for o in added_objects if isinstance(o, AgentVersionRow)),
            None,
        )

        assert new_version is not None
        assert new_version.version == 3  # 2 + 1


class TestAgentServiceRevert:
    """Tests for agent revert functionality."""

    @pytest.mark.asyncio
    async def test_revert_creates_new_version_with_reference(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Reverting should create a new version pointing to the target."""
        agent_id = str(uuid4())
        target_version_id = str(uuid4())

        # Mock agent
        mock_agent = AgentRow(
            id=agent_id,
            owner_id="test_owner",
            tenant_id="test_tenant",
            name="test-agent",
            active_version_id=str(uuid4()),
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

        # Mock target version
        mock_target = AgentVersionRow(
            id=target_version_id,
            agent_id=agent_id,
            owner_id="test_owner",
            tenant_id="test_tenant",
            version=1,
            system_prompt="Original prompt",
            model="gpt-4",
            sync_budget=25,
            async_budget=80,
            config={},
            created_at=datetime.now(UTC),
            created_by="test_owner",
        )

        # Create results for each query
        agent_result = MagicMock()
        agent_result.scalar_one_or_none.return_value = mock_agent

        version_result = MagicMock()
        version_result.scalar_one_or_none.return_value = mock_target

        max_version_result = MagicMock()
        max_version_result.scalar.return_value = 2

        mock_session.execute = AsyncMock(
            side_effect=[agent_result, version_result, max_version_result]
        )

        service = AgentService(mock_session, mock_user_ctx)
        await service.revert_to_version(agent_id, target_version_id)

        # Find the reverted version
        added_objects = [call.args[0] for call in mock_session.add.call_args_list]
        reverted = next(
            (o for o in added_objects if isinstance(o, AgentVersionRow)),
            None,
        )

        assert reverted is not None
        assert reverted.version == 3
        assert reverted.reverted_from_version_id == target_version_id
        assert reverted.system_prompt == mock_target.system_prompt
        assert reverted.model == mock_target.model
