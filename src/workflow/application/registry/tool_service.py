"""Tool service - CRUD for tool packs and tools."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.application.audit import AuditWriter
from workflow.domain.models import ApprovalPolicy, AuditKind
from workflow.infrastructure.database.models import (
    AgentToolBindingRow,
    ToolPackRow,
    ToolRow,
)

if TYPE_CHECKING:
    from workflow.domain.protocols import UserContext

logger = structlog.get_logger()


class ToolService:
    """
    Service for tool pack and tool management.

    Tool packs group related tools. Each tool has a schema and
    read-only flag. Bindings connect tools to agent versions
    with approval policies.
    """

    def __init__(self, session: AsyncSession, user_ctx: UserContext) -> None:
        self._session = session
        self._user_ctx = user_ctx
        self._audit = AuditWriter(session)

    # =========================================================================
    # Tool Packs
    # =========================================================================

    async def create_tool_pack(
        self,
        name: str,
        *,
        description: str | None = None,
    ) -> ToolPackRow:
        """Create a new tool pack."""
        now = datetime.now(UTC)
        pack_id = str(uuid4())

        pack = ToolPackRow(
            id=pack_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            name=name,
            description=description,
            created_at=now,
            updated_at=now,
        )
        self._session.add(pack)

        await self._audit.write(
            self._user_ctx,
            AuditKind.TOOL_PACK_CREATE,
            "tool_pack",
            pack_id,
            {"name": name},
            outbox_event_type="tool_pack.created",
        )

        await self._session.flush()
        logger.info("tool_pack_created", pack_id=pack_id, name=name)
        return pack

    async def get_tool_pack(self, pack_id: str) -> ToolPackRow | None:
        """Get a tool pack by ID."""
        result = await self._session.execute(
            select(ToolPackRow).where(
                ToolPackRow.id == pack_id,
                ToolPackRow.owner_id == self._user_ctx.owner_id,
                ToolPackRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_tool_pack_by_name(self, name: str) -> ToolPackRow | None:
        """Get a tool pack by name."""
        result = await self._session.execute(
            select(ToolPackRow).where(
                ToolPackRow.name == name,
                ToolPackRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_tool_packs(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ToolPackRow]:
        """List all tool packs."""
        result = await self._session.execute(
            select(ToolPackRow)
            .where(
                ToolPackRow.owner_id == self._user_ctx.owner_id,
                ToolPackRow.tenant_id == self._user_ctx.tenant_id,
            )
            .order_by(ToolPackRow.name)
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    # =========================================================================
    # Tools
    # =========================================================================

    async def create_tool(
        self,
        tool_pack_id: str,
        name: str,
        *,
        description: str | None = None,
        schema: dict[str, Any] | None = None,
        is_read_only: bool = False,
    ) -> ToolRow:
        """Create a new tool within a pack."""
        pack = await self.get_tool_pack(tool_pack_id)
        if pack is None:
            raise ValueError(f"Tool pack {tool_pack_id} not found")

        now = datetime.now(UTC)
        tool_id = str(uuid4())

        tool = ToolRow(
            id=tool_id,
            tool_pack_id=tool_pack_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            name=name,
            description=description,
            schema_=schema or {},
            is_read_only=is_read_only,
            created_at=now,
            updated_at=now,
        )
        self._session.add(tool)

        await self._audit.write(
            self._user_ctx,
            AuditKind.TOOL_CREATE,
            "tool",
            tool_id,
            {
                "tool_pack_id": tool_pack_id,
                "name": name,
                "is_read_only": is_read_only,
            },
            outbox_event_type="tool.created",
        )

        await self._session.flush()
        logger.info("tool_created", tool_id=tool_id, name=name, pack_id=tool_pack_id)
        return tool

    async def get_tool(self, tool_id: str) -> ToolRow | None:
        """Get a tool by ID."""
        result = await self._session.execute(
            select(ToolRow).where(
                ToolRow.id == tool_id,
                ToolRow.owner_id == self._user_ctx.owner_id,
                ToolRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_tools(
        self,
        tool_pack_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ToolRow]:
        """List all tools in a pack."""
        result = await self._session.execute(
            select(ToolRow)
            .where(
                ToolRow.tool_pack_id == tool_pack_id,
                ToolRow.owner_id == self._user_ctx.owner_id,
                ToolRow.tenant_id == self._user_ctx.tenant_id,
            )
            .order_by(ToolRow.name)
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    # =========================================================================
    # Bindings
    # =========================================================================

    async def create_binding(
        self,
        agent_version_id: str,
        tool_id: str,
        *,
        approval_policy: ApprovalPolicy | None = None,
    ) -> AgentToolBindingRow:
        """
        Create a binding between an agent version and a tool.

        Default approval policy:
        - 'none' for read-only tools
        - 'required' for write tools (default: block)
        """
        tool = await self.get_tool(tool_id)
        if tool is None:
            raise ValueError(f"Tool {tool_id} not found")

        # Determine approval policy
        if approval_policy is None:
            approval_policy = (
                ApprovalPolicy.NONE if tool.is_read_only else ApprovalPolicy.REQUIRED
            )

        now = datetime.now(UTC)
        binding_id = str(uuid4())

        binding = AgentToolBindingRow(
            id=binding_id,
            agent_version_id=agent_version_id,
            tool_id=tool_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            approval_policy=approval_policy.value,
            created_at=now,
        )
        self._session.add(binding)

        await self._audit.write(
            self._user_ctx,
            AuditKind.BINDING_CREATE,
            "agent_tool_binding",
            binding_id,
            {
                "agent_version_id": agent_version_id,
                "tool_id": tool_id,
                "approval_policy": approval_policy.value,
            },
            outbox_event_type="binding.created",
        )

        await self._session.flush()
        logger.info(
            "binding_created",
            binding_id=binding_id,
            agent_version_id=agent_version_id,
            tool_id=tool_id,
        )
        return binding

    async def get_binding(
        self,
        agent_version_id: str,
        tool_id: str,
    ) -> AgentToolBindingRow | None:
        """Get the binding between an agent version and a tool."""
        result = await self._session.execute(
            select(AgentToolBindingRow).where(
                AgentToolBindingRow.agent_version_id == agent_version_id,
                AgentToolBindingRow.tool_id == tool_id,
                AgentToolBindingRow.owner_id == self._user_ctx.owner_id,
                AgentToolBindingRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def requires_approval(
        self,
        agent_version_id: str,
        tool_id: str,
    ) -> bool:
        """
        Check if a tool call requires approval.

        Returns True if no binding exists (fail-safe: require approval).
        """
        binding = await self.get_binding(agent_version_id, tool_id)
        if binding is None:
            # No binding = require approval (fail-safe)
            return True
        return binding.approval_policy == ApprovalPolicy.REQUIRED.value
