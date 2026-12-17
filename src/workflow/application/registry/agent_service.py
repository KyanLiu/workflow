"""Agent service - CRUD and versioning for agents."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.application.audit import AuditWriter
from workflow.domain.models import AuditKind
from workflow.infrastructure.database.models import (
    AgentRow,
    AgentToolBindingRow,
    AgentVersionRow,
)

if TYPE_CHECKING:
    from workflow.domain.protocols import UserContext

logger = structlog.get_logger()


class AgentService:
    """
    Service for agent management with versioning and rollback.

    Every config change creates a new agent_version row.
    Rollback creates a new version pointing back to the target.
    """

    def __init__(self, session: AsyncSession, user_ctx: UserContext) -> None:
        self._session = session
        self._user_ctx = user_ctx
        self._audit = AuditWriter(session)

    async def create_agent(
        self,
        name: str,
        system_prompt: str,
        model: str,
        *,
        description: str | None = None,
        sync_budget: int = 25,
        async_budget: int = 80,
        config: dict[str, Any] | None = None,
    ) -> AgentRow:
        """
        Create a new agent with its initial version.

        Returns the agent row with active_version_id set.
        """
        now = datetime.now(UTC)
        agent_id = str(uuid4())
        version_id = str(uuid4())

        # Create agent
        agent = AgentRow(
            id=agent_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            name=name,
            description=description,
            active_version_id=version_id,
            created_at=now,
            updated_at=now,
        )
        self._session.add(agent)

        # Create initial version (v1)
        version = AgentVersionRow(
            id=version_id,
            agent_id=agent_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            version=1,
            system_prompt=system_prompt,
            model=model,
            sync_budget=sync_budget,
            async_budget=async_budget,
            config=config or {},
            created_at=now,
            created_by=self._user_ctx.owner_id,
        )
        self._session.add(version)

        await self._audit.write(
            self._user_ctx,
            AuditKind.AGENT_CREATE,
            "agent",
            agent_id,
            {"name": name, "version_id": version_id},
            outbox_event_type="agent.created",
        )

        await self._session.flush()
        logger.info("agent_created", agent_id=agent_id, name=name)
        return agent

    async def get_agent(self, agent_id: str) -> AgentRow | None:
        """Get an agent by ID."""
        result = await self._session.execute(
            select(AgentRow).where(
                AgentRow.id == agent_id,
                AgentRow.owner_id == self._user_ctx.owner_id,
                AgentRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_agent_by_name(self, name: str) -> AgentRow | None:
        """Get an agent by name."""
        result = await self._session.execute(
            select(AgentRow).where(
                AgentRow.name == name,
                AgentRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_agents(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AgentRow]:
        """List all agents for the current tenant."""
        result = await self._session.execute(
            select(AgentRow)
            .where(
                AgentRow.owner_id == self._user_ctx.owner_id,
                AgentRow.tenant_id == self._user_ctx.tenant_id,
            )
            .order_by(AgentRow.name)
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def get_version(self, version_id: str) -> AgentVersionRow | None:
        """Get a specific agent version."""
        result = await self._session.execute(
            select(AgentVersionRow).where(
                AgentVersionRow.id == version_id,
                AgentVersionRow.owner_id == self._user_ctx.owner_id,
                AgentVersionRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_active_version(self, agent_id: str) -> AgentVersionRow | None:
        """Get the active version for an agent."""
        agent = await self.get_agent(agent_id)
        if agent is None or agent.active_version_id is None:
            return None
        return await self.get_version(agent.active_version_id)

    async def list_versions(
        self,
        agent_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[AgentVersionRow]:
        """List all versions of an agent, newest first."""
        result = await self._session.execute(
            select(AgentVersionRow)
            .where(
                AgentVersionRow.agent_id == agent_id,
                AgentVersionRow.owner_id == self._user_ctx.owner_id,
                AgentVersionRow.tenant_id == self._user_ctx.tenant_id,
            )
            .order_by(AgentVersionRow.version.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def save_version(
        self,
        agent_id: str,
        system_prompt: str,
        model: str,
        *,
        sync_budget: int = 25,
        async_budget: int = 80,
        config: dict[str, Any] | None = None,
        activate: bool = True,
    ) -> AgentVersionRow:
        """
        Save a new version of an agent's config.

        If activate=True (default), sets this as the active version.
        """
        agent = await self.get_agent(agent_id)
        if agent is None:
            raise ValueError(f"Agent {agent_id} not found")

        # Get current max version
        result = await self._session.execute(
            select(AgentVersionRow.version)
            .where(AgentVersionRow.agent_id == agent_id)
            .order_by(AgentVersionRow.version.desc())
            .limit(1)
        )
        current_version = result.scalar() or 0

        now = datetime.now(UTC)
        version_id = str(uuid4())
        new_version_num = current_version + 1

        version = AgentVersionRow(
            id=version_id,
            agent_id=agent_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            version=new_version_num,
            system_prompt=system_prompt,
            model=model,
            sync_budget=sync_budget,
            async_budget=async_budget,
            config=config or {},
            created_at=now,
            created_by=self._user_ctx.owner_id,
        )
        self._session.add(version)

        if activate:
            agent.active_version_id = version_id
            agent.updated_at = now

        await self._audit.write(
            self._user_ctx,
            AuditKind.VERSION_SAVE,
            "agent_version",
            version_id,
            {
                "agent_id": agent_id,
                "version": new_version_num,
                "activated": activate,
            },
            outbox_event_type="agent.version_saved",
        )

        await self._session.flush()
        logger.info(
            "agent_version_saved",
            agent_id=agent_id,
            version_id=version_id,
            version=new_version_num,
        )
        return version

    async def revert_to_version(
        self,
        agent_id: str,
        target_version_id: str,
    ) -> AgentVersionRow:
        """
        Revert an agent to a previous version.

        Creates a new version with the same config as the target,
        marking it as reverted_from the target.
        """
        agent = await self.get_agent(agent_id)
        if agent is None:
            raise ValueError(f"Agent {agent_id} not found")

        target = await self.get_version(target_version_id)
        if target is None or target.agent_id != agent_id:
            raise ValueError(f"Version {target_version_id} not found for agent {agent_id}")

        # Get current max version
        result = await self._session.execute(
            select(AgentVersionRow.version)
            .where(AgentVersionRow.agent_id == agent_id)
            .order_by(AgentVersionRow.version.desc())
            .limit(1)
        )
        current_version = result.scalar() or 0

        now = datetime.now(UTC)
        version_id = str(uuid4())
        new_version_num = current_version + 1

        # Create new version copying from target
        version = AgentVersionRow(
            id=version_id,
            agent_id=agent_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            version=new_version_num,
            system_prompt=target.system_prompt,
            model=target.model,
            sync_budget=target.sync_budget,
            async_budget=target.async_budget,
            config=target.config,
            reverted_from_version_id=target_version_id,
            created_at=now,
            created_by=self._user_ctx.owner_id,
        )
        self._session.add(version)

        # Activate the new version
        agent.active_version_id = version_id
        agent.updated_at = now

        await self._audit.write(
            self._user_ctx,
            AuditKind.VERSION_REVERT,
            "agent_version",
            version_id,
            {
                "agent_id": agent_id,
                "version": new_version_num,
                "reverted_from": target_version_id,
                "reverted_from_version": target.version,
            },
            outbox_event_type="agent.version_reverted",
        )

        await self._session.flush()
        logger.info(
            "agent_version_reverted",
            agent_id=agent_id,
            version_id=version_id,
            version=new_version_num,
            reverted_from=target_version_id,
        )
        return version

    async def promote_version(
        self,
        agent_id: str,
        version_id: str,
    ) -> None:
        """
        Promote a version to active without creating a new one.

        Used by validation gate after tests pass.
        """
        agent = await self.get_agent(agent_id)
        if agent is None:
            raise ValueError(f"Agent {agent_id} not found")

        version = await self.get_version(version_id)
        if version is None or version.agent_id != agent_id:
            raise ValueError(f"Version {version_id} not found for agent {agent_id}")

        agent.active_version_id = version_id
        agent.updated_at = datetime.now(UTC)

        await self._audit.write(
            self._user_ctx,
            AuditKind.VERSION_PROMOTE,
            "agent_version",
            version_id,
            {
                "agent_id": agent_id,
                "version": version.version,
            },
            outbox_event_type="agent.version_promoted",
        )

        await self._session.flush()
        logger.info(
            "agent_version_promoted",
            agent_id=agent_id,
            version_id=version_id,
            version=version.version,
        )

    async def get_bindings(
        self,
        agent_version_id: str,
    ) -> list[AgentToolBindingRow]:
        """Get all tool bindings for an agent version."""
        result = await self._session.execute(
            select(AgentToolBindingRow)
            .where(
                AgentToolBindingRow.agent_version_id == agent_version_id,
                AgentToolBindingRow.owner_id == self._user_ctx.owner_id,
                AgentToolBindingRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return list(result.scalars().all())
