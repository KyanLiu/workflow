"""Audit log writer with monotonic sequence and outbox coupling."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, TYPE_CHECKING

import structlog
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.domain.models import AuditKind
from workflow.infrastructure.database.models import AuditLogRow, OutboxRow

if TYPE_CHECKING:
    from workflow.domain.protocols import UserContext

logger = structlog.get_logger()


class AuditWriter:
    """
    Audit log writer with monotonic sequence guarantee.

    Writes are coupled through the outbox pattern:
    - Audit entry and outbox entry are written in the same transaction
    - This ensures state changes and their audit records commit together
    - A background worker can process outbox entries for external delivery

    The audit log is append-only; no updates or deletes are exposed.
    Retention is separate from trace retention.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._lock = asyncio.Lock()

    async def write(
        self,
        user_ctx: UserContext,
        kind: AuditKind,
        entity_type: str,
        entity_id: str,
        payload: dict[str, Any] | None = None,
        *,
        outbox_event_type: str | None = None,
    ) -> int:
        """
        Write an audit log entry with optional outbox coupling.

        Args:
            user_ctx: User context for owner_id and tenant_id
            kind: The kind of audit event
            entity_type: Type of entity (e.g., 'thread', 'run')
            entity_id: ID of the entity
            payload: Additional data to store
            outbox_event_type: If set, also write an outbox entry

        Returns:
            The monotonic sequence ID of the audit entry

        Thread-safety: Uses a lock to ensure monotonic ordering within
        this process. Database BIGSERIAL ensures global monotonicity.
        """
        async with self._lock:
            audit_row = AuditLogRow(
                owner_id=user_ctx.owner_id,
                tenant_id=user_ctx.tenant_id,
                kind=kind.value,
                entity_type=entity_type,
                entity_id=entity_id,
                payload=payload or {},
                created_at=datetime.now(timezone.utc),
            )
            self._session.add(audit_row)

            # Flush to get the generated ID
            await self._session.flush()

            if outbox_event_type:
                outbox_row = OutboxRow(
                    owner_id=user_ctx.owner_id,
                    tenant_id=user_ctx.tenant_id,
                    event_type=outbox_event_type,
                    payload={
                        "audit_log_id": audit_row.id,
                        "kind": kind.value,
                        "entity_type": entity_type,
                        "entity_id": entity_id,
                        **(payload or {}),
                    },
                    audit_log_id=audit_row.id,
                    created_at=datetime.now(timezone.utc),
                )
                self._session.add(outbox_row)

            logger.debug(
                "audit_entry_written",
                audit_id=audit_row.id,
                kind=kind.value,
                entity_type=entity_type,
                entity_id=entity_id,
                has_outbox=outbox_event_type is not None,
            )

            return audit_row.id

    async def get_latest_sequence(self) -> int | None:
        """Get the latest audit log sequence number."""
        result = await self._session.execute(
            select(func.max(AuditLogRow.id))
        )
        return result.scalar()

    async def verify_monotonicity(self, expected_next: int) -> bool:
        """
        Verify that the next sequence number matches expected.

        Used for consistency checks in backup/restore operations.
        """
        latest = await self.get_latest_sequence()
        if latest is None:
            return expected_next == 1
        return latest + 1 == expected_next
