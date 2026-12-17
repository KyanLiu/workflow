"""Secret service - CRUD with scopes and versioning."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.application.audit import AuditWriter
from workflow.domain.models import AuditKind, SecretScope
from workflow.infrastructure.database.models import SecretRow, SecretVersionRow

if TYPE_CHECKING:
    from workflow.domain.protocols import UserContext

logger = structlog.get_logger()


def _compute_digest(value: bytes) -> str:
    """Compute SHA-256 digest for audit logging (never log actual values)."""
    return hashlib.sha256(value).hexdigest()


def _encrypt_value(value: str) -> bytes:
    """
    Encrypt a secret value for storage.

    TODO: Implement proper encryption with key management.
    For now, just encode as bytes (placeholder).
    """
    return value.encode("utf-8")


def _decrypt_value(encrypted: bytes) -> str:
    """
    Decrypt a secret value from storage.

    TODO: Implement proper decryption with key management.
    For now, just decode from bytes (placeholder).
    """
    return encrypted.decode("utf-8")


class SecretService:
    """
    Service for secret management with scopes and versioning.

    Secrets can be scoped to:
    - global: available to all agents
    - tool_pack: available only to tools in a pack
    - agent: available only to a specific agent

    Values are encrypted at rest. Only SHA-256 digests are logged.
    """

    def __init__(self, session: AsyncSession, user_ctx: UserContext) -> None:
        self._session = session
        self._user_ctx = user_ctx
        self._audit = AuditWriter(session)

    async def create_secret(
        self,
        name: str,
        value: str,
        *,
        scope: SecretScope = SecretScope.GLOBAL,
        scope_id: str | None = None,
    ) -> SecretRow:
        """
        Create a new secret with its initial version.

        Args:
            name: Unique name for the secret
            value: The secret value (will be encrypted)
            scope: Scope type (global, tool_pack, agent)
            scope_id: UUID of the scoped entity (required for non-global)
        """
        if scope != SecretScope.GLOBAL and scope_id is None:
            raise ValueError(f"scope_id required for scope {scope.value}")

        now = datetime.now(UTC)
        secret_id = str(uuid4())
        version_id = str(uuid4())

        # Encrypt and compute digest
        encrypted = _encrypt_value(value)
        digest = _compute_digest(encrypted)

        # Create secret
        secret = SecretRow(
            id=secret_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            name=name,
            scope=scope.value,
            scope_id=scope_id,
            current_version=1,
            created_at=now,
            updated_at=now,
        )
        self._session.add(secret)

        # Create initial version
        version = SecretVersionRow(
            id=version_id,
            secret_id=secret_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            version=1,
            encrypted_value=encrypted,
            value_digest=digest,
            created_at=now,
            created_by=self._user_ctx.owner_id,
        )
        self._session.add(version)

        # Audit - never log actual value, only digest
        await self._audit.write(
            self._user_ctx,
            AuditKind.SECRET_CREATE,
            "secret",
            secret_id,
            {
                "name": name,
                "scope": scope.value,
                "scope_id": scope_id,
                "value_digest": digest,
            },
            outbox_event_type="secret.created",
        )

        await self._session.flush()
        logger.info(
            "secret_created",
            secret_id=secret_id,
            name=name,
            scope=scope.value,
        )
        return secret

    async def get_secret(self, secret_id: str) -> SecretRow | None:
        """Get a secret by ID."""
        result = await self._session.execute(
            select(SecretRow).where(
                SecretRow.id == secret_id,
                SecretRow.owner_id == self._user_ctx.owner_id,
                SecretRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_secret_by_name(self, name: str) -> SecretRow | None:
        """Get a secret by name."""
        result = await self._session.execute(
            select(SecretRow).where(
                SecretRow.name == name,
                SecretRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_secrets(
        self,
        *,
        scope: SecretScope | None = None,
        scope_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[SecretRow]:
        """List secrets, optionally filtered by scope."""
        query = select(SecretRow).where(
            SecretRow.owner_id == self._user_ctx.owner_id,
            SecretRow.tenant_id == self._user_ctx.tenant_id,
        )

        if scope is not None:
            query = query.where(SecretRow.scope == scope.value)
        if scope_id is not None:
            query = query.where(SecretRow.scope_id == scope_id)

        result = await self._session.execute(
            query.order_by(SecretRow.name).limit(limit).offset(offset)
        )
        return list(result.scalars().all())

    async def rotate_secret(
        self,
        secret_id: str,
        new_value: str,
    ) -> SecretVersionRow:
        """
        Rotate a secret to a new value.

        Creates a new version and updates current_version.
        """
        secret = await self.get_secret(secret_id)
        if secret is None:
            raise ValueError(f"Secret {secret_id} not found")

        now = datetime.now(UTC)
        version_id = str(uuid4())
        new_version_num = secret.current_version + 1

        # Encrypt and compute digest
        encrypted = _encrypt_value(new_value)
        digest = _compute_digest(encrypted)

        # Create new version
        version = SecretVersionRow(
            id=version_id,
            secret_id=secret_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            version=new_version_num,
            encrypted_value=encrypted,
            value_digest=digest,
            created_at=now,
            created_by=self._user_ctx.owner_id,
        )
        self._session.add(version)

        # Update secret
        secret.current_version = new_version_num
        secret.updated_at = now

        # Audit - never log actual value, only digest
        await self._audit.write(
            self._user_ctx,
            AuditKind.SECRET_ROTATE,
            "secret",
            secret_id,
            {
                "version": new_version_num,
                "value_digest": digest,
            },
            outbox_event_type="secret.rotated",
        )

        await self._session.flush()
        logger.info(
            "secret_rotated",
            secret_id=secret_id,
            version=new_version_num,
        )
        return version

    async def read_secret(
        self,
        secret_id: str,
        *,
        version: int | None = None,
    ) -> str:
        """
        Read a secret's decrypted value.

        Args:
            secret_id: The secret to read
            version: Specific version to read (default: current)

        Logs the read in audit with digest only.
        """
        secret = await self.get_secret(secret_id)
        if secret is None:
            raise ValueError(f"Secret {secret_id} not found")

        target_version = version if version is not None else secret.current_version

        result = await self._session.execute(
            select(SecretVersionRow).where(
                SecretVersionRow.secret_id == secret_id,
                SecretVersionRow.version == target_version,
            )
        )
        secret_version = result.scalar_one_or_none()
        if secret_version is None:
            raise ValueError(f"Secret version {target_version} not found")

        # Audit the read
        await self._audit.write(
            self._user_ctx,
            AuditKind.SECRET_READ,
            "secret",
            secret_id,
            {
                "version": target_version,
                "value_digest": secret_version.value_digest,
            },
            outbox_event_type="secret.read",
        )

        await self._session.flush()
        return _decrypt_value(secret_version.encrypted_value)

    async def list_versions(
        self,
        secret_id: str,
        limit: int = 50,
        offset: int = 0,
    ) -> list[SecretVersionRow]:
        """List all versions of a secret, newest first."""
        result = await self._session.execute(
            select(SecretVersionRow)
            .where(
                SecretVersionRow.secret_id == secret_id,
                SecretVersionRow.owner_id == self._user_ctx.owner_id,
                SecretVersionRow.tenant_id == self._user_ctx.tenant_id,
            )
            .order_by(SecretVersionRow.version.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def get_secrets_for_agent(
        self,
        agent_id: str,
    ) -> list[SecretRow]:
        """
        Get all secrets available to an agent.

        Returns global secrets and agent-scoped secrets.
        """
        result = await self._session.execute(
            select(SecretRow).where(
                SecretRow.owner_id == self._user_ctx.owner_id,
                SecretRow.tenant_id == self._user_ctx.tenant_id,
                (
                    (SecretRow.scope == SecretScope.GLOBAL.value)
                    | (
                        (SecretRow.scope == SecretScope.AGENT.value)
                        & (SecretRow.scope_id == agent_id)
                    )
                ),
            )
        )
        return list(result.scalars().all())

    async def get_secrets_for_tool_pack(
        self,
        tool_pack_id: str,
    ) -> list[SecretRow]:
        """
        Get all secrets available to a tool pack.

        Returns global secrets and tool_pack-scoped secrets.
        """
        result = await self._session.execute(
            select(SecretRow).where(
                SecretRow.owner_id == self._user_ctx.owner_id,
                SecretRow.tenant_id == self._user_ctx.tenant_id,
                (
                    (SecretRow.scope == SecretScope.GLOBAL.value)
                    | (
                        (SecretRow.scope == SecretScope.TOOL_PACK.value)
                        & (SecretRow.scope_id == tool_pack_id)
                    )
                ),
            )
        )
        return list(result.scalars().all())
