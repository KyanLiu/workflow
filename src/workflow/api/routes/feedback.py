"""Feedback endpoints."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select

from workflow.api.dependencies import CurrentUser, DbSession
from workflow.application.audit import AuditWriter
from workflow.domain.models import AuditKind, FeedbackScore
from workflow.infrastructure.database.models import FeedbackRow, RunRow

router = APIRouter()


class FeedbackCreate(BaseModel):
    """Request to create feedback."""

    run_id: str
    score: FeedbackScore
    comment: str | None = None


class FeedbackResponse(BaseModel):
    """Feedback response model."""

    id: str
    run_id: str
    owner_id: str
    tenant_id: str
    score: str
    comment: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.post("/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
async def create_feedback(
    body: FeedbackCreate,
    session: DbSession,
    user: CurrentUser,
) -> FeedbackResponse:
    """Create feedback for a run."""
    # Verify run exists and belongs to user
    result = await session.execute(
        select(RunRow).where(
            RunRow.id == body.run_id,
            RunRow.owner_id == user.owner_id,
            RunRow.tenant_id == user.tenant_id,
        )
    )
    run = result.scalar_one_or_none()

    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run {body.run_id} not found",
        )

    now = datetime.now(timezone.utc)
    feedback_id = str(uuid4())

    feedback = FeedbackRow(
        id=feedback_id,
        run_id=body.run_id,
        owner_id=user.owner_id,
        tenant_id=user.tenant_id,
        score=body.score.value,
        comment=body.comment,
        created_at=now,
    )
    session.add(feedback)

    # Write audit log
    audit = AuditWriter(session)
    await audit.write(
        user,
        AuditKind.FEEDBACK_CREATE,
        "feedback",
        feedback_id,
        {"run_id": body.run_id, "score": body.score.value},
        outbox_event_type="feedback.created",
    )

    await session.flush()

    return FeedbackResponse(
        id=feedback.id,
        run_id=feedback.run_id,
        owner_id=feedback.owner_id,
        tenant_id=feedback.tenant_id,
        score=feedback.score,
        comment=feedback.comment,
        created_at=feedback.created_at,
    )
