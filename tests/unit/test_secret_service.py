"""Unit tests for SecretService."""

from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from workflow.application.registry.secret_service import SecretService, _compute_digest
from workflow.domain.models import SecretScope
from workflow.infrastructure.database.models import SecretRow, SecretVersionRow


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
def secret_service(mock_session: AsyncMock, mock_user_ctx: MagicMock) -> SecretService:
    """Create a SecretService with mocked dependencies."""
    return SecretService(mock_session, mock_user_ctx)


class TestSecretServiceCreate:
    """Tests for secret creation."""

    @pytest.mark.asyncio
    async def test_create_secret_adds_secret_and_version(
        self,
        secret_service: SecretService,
        mock_session: AsyncMock,
    ) -> None:
        """Creating a secret should add both secret and version rows."""
        await secret_service.create_secret(
            name="api-key",
            value="super-secret-value",
        )

        # Should add secret, version, audit, and outbox
        assert mock_session.add.call_count >= 2
        added_objects = [call.args[0] for call in mock_session.add.call_args_list]

        secret = next(o for o in added_objects if isinstance(o, SecretRow))
        version = next(o for o in added_objects if isinstance(o, SecretVersionRow))

        assert secret.name == "api-key"
        assert secret.scope == SecretScope.GLOBAL.value
        assert secret.current_version == 1
        assert version.version == 1
        # Encrypted value exists (placeholder encryption encodes to bytes)
        assert version.encrypted_value is not None
        assert isinstance(version.encrypted_value, bytes)

    @pytest.mark.asyncio
    async def test_create_secret_computes_digest(
        self,
        secret_service: SecretService,
        mock_session: AsyncMock,
    ) -> None:
        """Secret version should have SHA-256 digest of encrypted value."""
        await secret_service.create_secret(
            name="api-key",
            value="test-value",
        )

        added_objects = [call.args[0] for call in mock_session.add.call_args_list]
        version = next(o for o in added_objects if isinstance(o, SecretVersionRow))

        # Digest should be 64 hex chars (SHA-256)
        assert len(version.value_digest) == 64
        assert all(c in "0123456789abcdef" for c in version.value_digest)

    @pytest.mark.asyncio
    async def test_create_scoped_secret_requires_scope_id(
        self,
        secret_service: SecretService,
    ) -> None:
        """Creating a non-global secret without scope_id should raise."""
        with pytest.raises(ValueError, match="scope_id required"):
            await secret_service.create_secret(
                name="agent-key",
                value="secret",
                scope=SecretScope.AGENT,
            )

    @pytest.mark.asyncio
    async def test_create_scoped_secret_with_scope_id(
        self,
        secret_service: SecretService,
        mock_session: AsyncMock,
    ) -> None:
        """Creating a scoped secret with scope_id should work."""
        agent_id = str(uuid4())

        await secret_service.create_secret(
            name="agent-key",
            value="secret",
            scope=SecretScope.AGENT,
            scope_id=agent_id,
        )

        added_objects = [call.args[0] for call in mock_session.add.call_args_list]
        secret = next(o for o in added_objects if isinstance(o, SecretRow))

        assert secret.scope == SecretScope.AGENT.value
        assert secret.scope_id == agent_id


class TestSecretServiceRotate:
    """Tests for secret rotation."""

    @pytest.mark.asyncio
    async def test_rotate_creates_new_version(
        self,
        mock_session: AsyncMock,
        mock_user_ctx: MagicMock,
    ) -> None:
        """Rotating a secret should create a new version."""
        secret_id = str(uuid4())

        # Mock existing secret
        mock_secret = SecretRow(
            id=secret_id,
            owner_id="test_owner",
            tenant_id="test_tenant",
            name="api-key",
            scope="global",
            current_version=2,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_secret
        mock_session.execute = AsyncMock(return_value=mock_result)

        service = SecretService(mock_session, mock_user_ctx)
        await service.rotate_secret(secret_id, "new-secret-value")

        # Should add new version
        added_objects = [call.args[0] for call in mock_session.add.call_args_list]
        new_version = next(
            (o for o in added_objects if isinstance(o, SecretVersionRow)),
            None,
        )

        assert new_version is not None
        assert new_version.version == 3  # 2 + 1
        assert new_version.secret_id == secret_id

        # Secret should be updated
        assert mock_secret.current_version == 3


class TestDigestFunction:
    """Tests for the digest computation function."""

    def test_digest_is_deterministic(self) -> None:
        """Same input should produce same digest."""
        value = b"test-secret"
        digest1 = _compute_digest(value)
        digest2 = _compute_digest(value)
        assert digest1 == digest2

    def test_different_values_different_digests(self) -> None:
        """Different inputs should produce different digests."""
        digest1 = _compute_digest(b"secret1")
        digest2 = _compute_digest(b"secret2")
        assert digest1 != digest2

    def test_digest_is_sha256_hex(self) -> None:
        """Digest should be 64 character hex string (SHA-256)."""
        digest = _compute_digest(b"test")
        assert len(digest) == 64
        assert all(c in "0123456789abcdef" for c in digest)
