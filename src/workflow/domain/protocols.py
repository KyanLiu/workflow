"""Domain protocols - interfaces that infrastructure implements."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Mapping


@runtime_checkable
class UserContext(Protocol):
    """
    Stub protocol for user context in a single-user system.

    In the current local-first deployment this returns fixed defaults.
    Multi-user implementations will resolve from request/session.
    """

    @property
    def owner_id(self) -> str:
        """The current user's owner identifier."""
        ...

    @property
    def tenant_id(self) -> str:
        """The current tenant identifier."""
        ...


@runtime_checkable
class Tracer(Protocol):
    """
    Protocol for distributed tracing.

    Implementations: NoopTracer (always available), LangfuseTracer (optional).
    """

    def trace(
        self,
        name: str,
        *,
        input: Mapping[str, Any] | None = None,  # noqa: A002
        metadata: Mapping[str, Any] | None = None,
    ) -> TraceContext:
        """Start a new trace span."""
        ...

    def flush(self) -> None:
        """Flush any buffered trace data."""
        ...


@runtime_checkable
class TraceContext(Protocol):
    """Context manager for a trace span."""

    @property
    def trace_id(self) -> str:
        """The trace identifier."""
        ...

    def set_output(self, output: Mapping[str, Any]) -> None:
        """Set the output of this span."""
        ...

    def set_error(self, error: BaseException) -> None:
        """Record an error on this span."""
        ...

    def end(self) -> None:
        """End this span."""
        ...

    def __enter__(self) -> TraceContext:
        ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        ...


@runtime_checkable
class AuthPort(Protocol):
    """
    Port for authentication.

    The static-token adapter is the single-user implementation.
    """

    async def validate_token(self, token: str) -> UserContext | None:
        """
        Validate a bearer token and return the associated user context.

        Returns None if the token is invalid.
        """
        ...
