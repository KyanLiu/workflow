"""Thread management endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from workflow.api.dependencies import CurrentUser, DbSession
from workflow.application.audit import AuditWriter
from workflow.domain.models import AuditKind
from workflow.infrastructure.database.models import ThreadRow

router = APIRouter()


class ThreadCreate(BaseModel):
    """Request to create a new thread."""

    title: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ThreadResponse(BaseModel):
    """Thread response model."""

    id: str
    owner_id: str
    tenant_id: str
    title: str | None
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ThreadListResponse(BaseModel):
    """List of threads response."""

    threads: list[ThreadResponse]
    total: int


@router.post("/threads", response_model=ThreadResponse, status_code=status.HTTP_201_CREATED)
async def create_thread(
    body: ThreadCreate,
    session: DbSession,
    user: CurrentUser,
) -> ThreadResponse:
    """Create a new conversation thread."""
    from datetime import timezone
    from uuid import uuid4

    now = datetime.now(timezone.utc)
    thread_id = str(uuid4())

    thread = ThreadRow(
        id=thread_id,
        owner_id=user.owner_id,
        tenant_id=user.tenant_id,
        title=body.title,
        metadata_=body.metadata,
        created_at=now,
        updated_at=now,
    )
    session.add(thread)

    # Write audit log
    audit = AuditWriter(session)
    await audit.write(
        user,
        AuditKind.THREAD_CREATE,
        "thread",
        thread_id,
        {"title": body.title},
        outbox_event_type="thread.created",
    )

    await session.flush()

    return ThreadResponse(
        id=thread.id,
        owner_id=thread.owner_id,
        tenant_id=thread.tenant_id,
        title=thread.title,
        metadata=thread.metadata_,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )


@router.get("/threads", response_model=ThreadListResponse)
async def list_threads(
    session: DbSession,
    user: CurrentUser,
    limit: int = 50,
    offset: int = 0,
) -> ThreadListResponse:
    """List conversation threads for the current user."""
    from sqlalchemy import select, func

    # Get total count
    count_result = await session.execute(
        select(func.count(ThreadRow.id)).where(
            ThreadRow.owner_id == user.owner_id,
            ThreadRow.tenant_id == user.tenant_id,
        )
    )
    total = count_result.scalar() or 0

    # Get threads
    result = await session.execute(
        select(ThreadRow)
        .where(
            ThreadRow.owner_id == user.owner_id,
            ThreadRow.tenant_id == user.tenant_id,
        )
        .order_by(ThreadRow.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    threads = result.scalars().all()

    return ThreadListResponse(
        threads=[
            ThreadResponse(
                id=t.id,
                owner_id=t.owner_id,
                tenant_id=t.tenant_id,
                title=t.title,
                metadata=t.metadata_,
                created_at=t.created_at,
                updated_at=t.updated_at,
            )
            for t in threads
        ],
        total=total,
    )


@router.get("/threads/{thread_id}", response_model=ThreadResponse)
async def get_thread(
    thread_id: str,
    session: DbSession,
    user: CurrentUser,
) -> ThreadResponse:
    """Get a specific thread by ID."""
    from sqlalchemy import select

    result = await session.execute(
        select(ThreadRow).where(
            ThreadRow.id == thread_id,
            ThreadRow.owner_id == user.owner_id,
            ThreadRow.tenant_id == user.tenant_id,
        )
    )
    thread = result.scalar_one_or_none()

    if thread is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Thread {thread_id} not found",
        )

    return ThreadResponse(
        id=thread.id,
        owner_id=thread.owner_id,
        tenant_id=thread.tenant_id,
        title=thread.title,
        metadata=thread.metadata_,
        created_at=thread.created_at,
        updated_at=thread.updated_at,
    )
