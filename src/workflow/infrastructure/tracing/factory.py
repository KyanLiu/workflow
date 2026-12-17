"""Tracer factory - creates appropriate tracer based on configuration."""

from __future__ import annotations

import structlog
from typing import TYPE_CHECKING

from workflow.infrastructure.tracing.noop import NoopTracer

if TYPE_CHECKING:
    from workflow.domain.protocols import Tracer
    from workflow.infrastructure.config import LangfuseSettings

logger = structlog.get_logger()


def create_tracer(settings: LangfuseSettings) -> Tracer:
    """
    Create the appropriate tracer based on settings.

    Returns LangfuseTracer if enabled and configured, otherwise NoopTracer.
    """
    if not settings.enabled:
        logger.info("tracing_disabled", tracer="noop")
        return NoopTracer()

    if not settings.public_key or not settings.secret_key:
        logger.warning(
            "langfuse_enabled_but_not_configured",
            message="Langfuse enabled but keys not set, falling back to NoopTracer",
        )
        return NoopTracer()

    try:
        from workflow.infrastructure.tracing.langfuse_tracer import LangfuseTracer

        tracer = LangfuseTracer(
            public_key=settings.public_key,
            secret_key=settings.secret_key,
            host=settings.host,
        )
        logger.info("tracing_enabled", tracer="langfuse", host=settings.host)
        return tracer
    except ImportError:
        logger.warning(
            "langfuse_not_installed",
            message="Langfuse package not installed, falling back to NoopTracer",
        )
        return NoopTracer()
