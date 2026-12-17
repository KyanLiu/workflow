"""Approval service - pending approval queue for risky tool calls."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import structlog
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.application.audit import AuditWriter
from workflow.domain.models import ApprovalStatus, AuditKind
from workflow.infrastructure.database.models import ApprovalRequestRow, SettingsRow

if TYPE_CHECKING:
    from workflow.domain.protocols import UserContext

logger = structlog.get_logger()

DEFAULT_AUTO_DENY_DAYS = 7


class ApprovalService:
    """
    Service for managing approval requests.

    When an agent attempts a tool call that requires approval,
    an ApprovalRequest is created. The request stays pending
    until approved, denied, or auto-denied after expiry.
    """

    def __init__(self, session: AsyncSession, user_ctx: UserContext) -> None:
        self._session = session
        self._user_ctx = user_ctx
        self._audit = AuditWriter(session)

    async def _get_auto_deny_days(self) -> int:
        """Get the auto-deny period from settings."""
        result = await self._session.execute(
            select(SettingsRow.approval_auto_deny_days).where(
                SettingsRow.scope == "global",
                SettingsRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        days = result.scalar_one_or_none()
        return days if days is not None else DEFAULT_AUTO_DENY_DAYS

    async def create_request(
        self,
        run_id: str,
        agent_id: str,
        agent_version_id: str,
        tool_id: str,
        arguments: dict[str, Any],
        *,
        reason: str | None = None,
    ) -> ApprovalRequestRow:
        """
        Create a new approval request for a tool call.

        The request will auto-deny after the configured period.
        """
        now = datetime.now(UTC)
        request_id = str(uuid4())
        auto_deny_days = await self._get_auto_deny_days()
        auto_deny_at = now + timedelta(days=auto_deny_days)

        request = ApprovalRequestRow(
            id=request_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            run_id=run_id,
            agent_id=agent_id,
            agent_version_id=agent_version_id,
            tool_id=tool_id,
            arguments=arguments,
            reason=reason,
            status=ApprovalStatus.PENDING.value,
            auto_deny_at=auto_deny_at,
            created_at=now,
        )
        self._session.add(request)

        await self._audit.write(
            self._user_ctx,
            AuditKind.APPROVAL_PENDING,
            "approval_request",
            request_id,
            {
                "run_id": run_id,
                "agent_id": agent_id,
                "tool_id": tool_id,
                "auto_deny_at": auto_deny_at.isoformat(),
            },
            outbox_event_type="approval.pending",
        )

        await self._session.flush()
        logger.info(
            "approval_request_created",
            request_id=request_id,
            run_id=run_id,
            agent_id=agent_id,
            tool_id=tool_id,
        )
        return request

    async def get_request(self, request_id: str) -> ApprovalRequestRow | None:
        """Get an approval request by ID."""
        result = await self._session.execute(
            select(ApprovalRequestRow).where(
                ApprovalRequestRow.id == request_id,
                ApprovalRequestRow.owner_id == self._user_ctx.owner_id,
                ApprovalRequestRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_pending(
        self,
        *,
        agent_id: str | None = None,
        run_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ApprovalRequestRow]:
        """List pending approval requests."""
        query = select(ApprovalRequestRow).where(
            ApprovalRequestRow.owner_id == self._user_ctx.owner_id,
            ApprovalRequestRow.tenant_id == self._user_ctx.tenant_id,
            ApprovalRequestRow.status == ApprovalStatus.PENDING.value,
        )

        if agent_id is not None:
            query = query.where(ApprovalRequestRow.agent_id == agent_id)
        if run_id is not None:
            query = query.where(ApprovalRequestRow.run_id == run_id)

        result = await self._session.execute(
            query.order_by(ApprovalRequestRow.created_at).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def approve(
        self,
        request_id: str,
        decided_by: str,
    ) -> ApprovalRequestRow:
        """Approve a pending request."""
        request = await self.get_request(request_id)
        if request is None:
            raise ValueError(f"Approval request {request_id} not found")
        if request.status != ApprovalStatus.PENDING.value:
            raise ValueError(f"Request {request_id} is not pending (status: {request.status})")

        now = datetime.now(UTC)
        request.status = ApprovalStatus.APPROVED.value
        request.decided_at = now
        request.decided_by = decided_by

        await self._audit.write(
            self._user_ctx,
            AuditKind.APPROVAL_APPROVED,
            "approval_request",
            request_id,
            {
                "decided_by": decided_by,
                "run_id": request.run_id,
                "tool_id": request.tool_id,
            },
            outbox_event_type="approval.approved",
        )

        await self._session.flush()
        logger.info(
            "approval_request_approved",
            request_id=request_id,
            decided_by=decided_by,
        )
        return request

    async def deny(
        self,
        request_id: str,
        decided_by: str,
    ) -> ApprovalRequestRow:
        """Deny a pending request."""
        request = await self.get_request(request_id)
        if request is None:
            raise ValueError(f"Approval request {request_id} not found")
        if request.status != ApprovalStatus.PENDING.value:
            raise ValueError(f"Request {request_id} is not pending (status: {request.status})")

        now = datetime.now(UTC)
        request.status = ApprovalStatus.DENIED.value
        request.decided_at = now
        request.decided_by = decided_by

        await self._audit.write(
            self._user_ctx,
            AuditKind.APPROVAL_DENIED,
            "approval_request",
            request_id,
            {
                "decided_by": decided_by,
                "run_id": request.run_id,
                "tool_id": request.tool_id,
            },
            outbox_event_type="approval.denied",
        )

        await self._session.flush()
        logger.info(
            "approval_request_denied",
            request_id=request_id,
            decided_by=decided_by,
        )
        return request

    async def process_expired(self) -> int:
        """
        Auto-deny all expired pending requests.

        Returns the number of requests auto-denied.
        Called by a background worker.
        """
        now = datetime.now(UTC)

        # Find expired pending requests
        result = await self._session.execute(
            select(ApprovalRequestRow).where(
                ApprovalRequestRow.status == ApprovalStatus.PENDING.value,
                ApprovalRequestRow.auto_deny_at <= now,
            )
        )
        expired = list(result.scalars().all())

        if not expired:
            return 0

        # Bulk update status
        await self._session.execute(
            update(ApprovalRequestRow)
            .where(
                ApprovalRequestRow.id.in_([r.id for r in expired]),
            )
            .values(
                status=ApprovalStatus.AUTO_DENIED.value,
                decided_at=now,
                decided_by="system:auto_deny",
            )
        )

        # Audit each
        for request in expired:
            await self._audit.write(
                self._user_ctx,
                AuditKind.APPROVAL_AUTO_DENIED,
                "approval_request",
                request.id,
                {
                    "run_id": request.run_id,
                    "tool_id": request.tool_id,
                    "auto_deny_at": request.auto_deny_at.isoformat(),
                },
                outbox_event_type="approval.auto_denied",
            )

        await self._session.flush()
        logger.info("approval_requests_auto_denied", count=len(expired))
        return len(expired)

    async def get_request_for_run(
        self,
        run_id: str,
        tool_id: str,
    ) -> ApprovalRequestRow | None:
        """Get the latest approval request for a specific run and tool."""
        result = await self._session.execute(
            select(ApprovalRequestRow)
            .where(
                ApprovalRequestRow.run_id == run_id,
                ApprovalRequestRow.tool_id == tool_id,
                ApprovalRequestRow.owner_id == self._user_ctx.owner_id,
                ApprovalRequestRow.tenant_id == self._user_ctx.tenant_id,
            )
            .order_by(ApprovalRequestRow.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def is_approved(
        self,
        run_id: str,
        tool_id: str,
    ) -> bool:
        """Check if there's an approved request for this run and tool."""
        request = await self.get_request_for_run(run_id, tool_id)
        return request is not None and request.status == ApprovalStatus.APPROVED.value
