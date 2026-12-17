"""No-operation tracer - always available fallback."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING
from collections.abc import Mapping
from uuid import uuid4

if TYPE_CHECKING:
    from workflow.domain.protocols import TraceContext


class NoopTraceContext:
    """No-op trace context that does nothing."""

    def __init__(self) -> None:
        self._trace_id = str(uuid4())

    @property
    def trace_id(self) -> str:
        """Return a unique trace ID even for no-op."""
        return self._trace_id

    def set_output(self, output: Mapping[str, Any]) -> None:
        """No-op."""
        pass

    def set_error(self, error: BaseException) -> None:
        """No-op."""
        pass

    def end(self) -> None:
        """No-op."""
        pass

    def __enter__(self) -> NoopTraceContext:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        pass


class NoopTracer:
    """
    No-operation tracer.

    Always available as a fallback when Langfuse is not configured.
    Satisfies the Tracer protocol with no external dependencies.
    """

    def trace(
        self,
        name: str,
        *,
        input: Mapping[str, Any] | None = None,  # noqa: A002
        metadata: Mapping[str, Any] | None = None,
    ) -> TraceContext:
        """Return a no-op trace context."""
        return NoopTraceContext()

    def flush(self) -> None:
        """No-op flush."""
        pass
