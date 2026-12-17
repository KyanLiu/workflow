"""Static token authentication adapter."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from workflow.infrastructure.config import AuthSettings


@dataclass(frozen=True)
class StaticUserContext:
    """
    User context for single-user deployment.

    Returns fixed defaults for owner_id and tenant_id.
    """

    owner_id: str
    tenant_id: str


class StaticTokenAuth:
    """
    Static token authentication adapter.

    Validates a single configured token for single-user deployment.
    Satisfies the AuthPort protocol.
    """

    def __init__(self, settings: AuthSettings) -> None:
        self._token = settings.static_token
        self._context = StaticUserContext(
            owner_id=settings.default_owner_id,
            tenant_id=settings.default_tenant_id,
        )

    async def validate_token(self, token: str) -> StaticUserContext | None:
        """
        Validate the bearer token.

        Returns the user context if valid, None otherwise.
        """
        if token == self._token:
            return self._context
        return None

    @property
    def context(self) -> StaticUserContext:
        """Get the default user context (for internal use)."""
        return self._context
