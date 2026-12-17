"""FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from workflow.api.routes import agents, approvals, chat, feedback, health, secrets, threads, tools
from workflow.infrastructure import get_settings
from workflow.infrastructure.database import create_engine, async_session_factory
from workflow.infrastructure.database.connection import close_engine
from workflow.infrastructure.tracing import create_tracer

logger = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan - startup and shutdown."""
    settings = get_settings()

    # Initialize database
    engine = create_engine(settings.db)
    app.state.session_factory = async_session_factory(engine)

    # Initialize tracer
    app.state.tracer = create_tracer(settings.langfuse)

    # Store settings
    app.state.settings = settings

    logger.info(
        "application_started",
        debug=settings.app.debug,
        langfuse_enabled=settings.langfuse.enabled,
    )

    yield

    # Cleanup
    app.state.tracer.flush()
    await close_engine()
    logger.info("application_stopped")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="Workflow Agent Platform",
        description="Single-user local-first agent platform with LangGraph orchestration",
        version="0.1.0",
        debug=settings.app.debug,
        lifespan=lifespan,
    )

    # CORS middleware for local development
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Include routers
    app.include_router(health.router, prefix="/_", tags=["health"])
    app.include_router(threads.router, prefix="/v1", tags=["threads"])
    app.include_router(chat.router, prefix="/v1", tags=["chat"])
    app.include_router(feedback.router, prefix="/v1", tags=["feedback"])

    # Registry routes
    app.include_router(agents.router, prefix="/v1", tags=["agents"])
    app.include_router(tools.router, prefix="/v1", tags=["tools"])
    app.include_router(secrets.router, prefix="/v1", tags=["secrets"])
    app.include_router(approvals.router, prefix="/v1", tags=["approvals"])

    # Scaffolded /v1/call/{agent_id} - 404s until piece 2
    from workflow.api.routes import call
    app.include_router(call.router, prefix="/v1", tags=["call"])

    return app
