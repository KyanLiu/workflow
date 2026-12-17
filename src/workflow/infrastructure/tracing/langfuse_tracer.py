"""Langfuse tracer implementation (optional dependency)."""

from __future__ import annotations

from typing import Any, TYPE_CHECKING, cast
from collections.abc import Mapping

if TYPE_CHECKING:
    from langfuse import Langfuse
    from langfuse.client import StatefulTraceClient
    from workflow.domain.protocols import TraceContext


class LangfuseTraceContext:
    """Langfuse trace context wrapping a Langfuse trace."""

    def __init__(self, trace: StatefulTraceClient) -> None:
        self._trace = trace

    @property
    def trace_id(self) -> str:
        """Return the Langfuse trace ID."""
        return cast(str, self._trace.id)

    def set_output(self, output: Mapping[str, Any]) -> None:
        """Set the trace output."""
        self._trace.update(output=dict(output))

    def set_error(self, error: BaseException) -> None:
        """Record an error on the trace."""
        self._trace.update(
            level="ERROR",
            status_message=str(error),
        )

    def end(self) -> None:
        """End the trace."""
        pass  # Langfuse traces auto-complete

    def __enter__(self) -> LangfuseTraceContext:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> None:
        if exc_val is not None:
            self.set_error(exc_val)


class LangfuseTracer:
    """
    Langfuse tracer implementation.

    Requires the langfuse package to be installed.
    """

    def __init__(
        self,
        public_key: str,
        secret_key: str,
        host: str = "https://cloud.langfuse.com",
    ) -> None:
        # Import here to make langfuse optional
        from langfuse import Langfuse

        self._client: Langfuse = Langfuse(
            public_key=public_key,
            secret_key=secret_key,
            host=host,
        )

    def trace(
        self,
        name: str,
        *,
        input: Mapping[str, Any] | None = None,  # noqa: A002
        metadata: Mapping[str, Any] | None = None,
    ) -> TraceContext:
        """Start a new Langfuse trace."""
        trace = self._client.trace(  # type: ignore[attr-defined]
            name=name,
            input=dict(input) if input else None,
            metadata=dict(metadata) if metadata else None,
        )
        return LangfuseTraceContext(trace)

    def flush(self) -> None:
        """Flush buffered trace data to Langfuse."""
        self._client.flush()
