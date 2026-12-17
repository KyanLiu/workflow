"""Health check endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import text

from workflow.api.dependencies import DbSession

router = APIRouter()


class HealthResponse(BaseModel):
    """Health check response."""

    status: str
    timestamp: str
    version: str
    checks: dict[str, Any]


class StatusResponse(BaseModel):
    """Simple status response."""

    status: str
    timestamp: str


@router.get("/status", response_model=StatusResponse)
async def status() -> StatusResponse:
    """Simple status check - always returns ok if the service is running."""
    return StatusResponse(
        status="ok",
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


@router.get("/health", response_model=HealthResponse)
async def health(request: Request, session: DbSession) -> HealthResponse:
    """
    Detailed health check with component status.

    Checks:
    - database: PostgreSQL connection
    - tracer: Tracing system status
    """
    checks: dict[str, Any] = {}

    # Check database
    try:
        result = await session.execute(text("SELECT 1"))
        result.scalar()
        checks["database"] = {"status": "ok"}
    except Exception as e:
        checks["database"] = {"status": "error", "message": str(e)}

    # Check tracer
    tracer = request.app.state.tracer
    tracer_type = type(tracer).__name__
    checks["tracer"] = {
        "status": "ok",
        "type": tracer_type,
    }

    # Overall status
    overall = "ok" if all(c.get("status") == "ok" for c in checks.values()) else "degraded"

    return HealthResponse(
        status=overall,
        timestamp=datetime.now(timezone.utc).isoformat(),
        version="0.1.0",
        checks=checks,
    )
