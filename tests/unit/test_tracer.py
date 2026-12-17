"""Unit tests for tracer protocols."""

from __future__ import annotations

import pytest

from workflow.infrastructure.tracing.noop import NoopTracer, NoopTraceContext


class TestNoopTracer:
    """Tests for NoopTracer implementation."""

    def test_trace_returns_context(self) -> None:
        """trace() returns a NoopTraceContext."""
        tracer = NoopTracer()
        ctx = tracer.trace("test-span")

        assert isinstance(ctx, NoopTraceContext)

    def test_trace_with_input_and_metadata(self) -> None:
        """trace() accepts input and metadata without error."""
        tracer = NoopTracer()
        ctx = tracer.trace(
            "test-span",
            input={"key": "value"},
            metadata={"run_id": "123"},
        )

        assert isinstance(ctx, NoopTraceContext)

    def test_flush_is_noop(self) -> None:
        """flush() completes without error."""
        tracer = NoopTracer()
        tracer.flush()  # Should not raise

    def test_context_has_trace_id(self) -> None:
        """NoopTraceContext has a unique trace_id."""
        tracer = NoopTracer()
        ctx1 = tracer.trace("span1")
        ctx2 = tracer.trace("span2")

        assert ctx1.trace_id is not None
        assert ctx2.trace_id is not None
        assert ctx1.trace_id != ctx2.trace_id

    def test_context_set_output_is_noop(self) -> None:
        """set_output() completes without error."""
        tracer = NoopTracer()
        ctx = tracer.trace("test")
        ctx.set_output({"result": "value"})  # Should not raise

    def test_context_set_error_is_noop(self) -> None:
        """set_error() completes without error."""
        tracer = NoopTracer()
        ctx = tracer.trace("test")
        ctx.set_error(ValueError("test error"))  # Should not raise

    def test_context_end_is_noop(self) -> None:
        """end() completes without error."""
        tracer = NoopTracer()
        ctx = tracer.trace("test")
        ctx.end()  # Should not raise

    def test_context_manager_protocol(self) -> None:
        """NoopTraceContext works as context manager."""
        tracer = NoopTracer()

        with tracer.trace("test") as ctx:
            assert isinstance(ctx, NoopTraceContext)
            ctx.set_output({"done": True})

    def test_context_manager_handles_exception(self) -> None:
        """Context manager doesn't suppress exceptions."""
        tracer = NoopTracer()

        with pytest.raises(ValueError, match="test error"):
            with tracer.trace("test"):
                raise ValueError("test error")

    def test_tracer_satisfies_protocol(self) -> None:
        """NoopTracer satisfies the Tracer protocol."""
        from workflow.domain.protocols import Tracer

        tracer = NoopTracer()
        assert isinstance(tracer, Tracer)

    def test_context_satisfies_protocol(self) -> None:
        """NoopTraceContext satisfies the TraceContext protocol."""
        from workflow.domain.protocols import TraceContext

        tracer = NoopTracer()
        ctx = tracer.trace("test")
        assert isinstance(ctx, TraceContext)
