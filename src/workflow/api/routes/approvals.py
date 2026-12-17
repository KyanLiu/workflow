"""Approval API routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.api.dependencies import get_session, get_user_context
from workflow.application.registry import ApprovalService
from workflow.domain.protocols import UserContext

router = APIRouter(prefix="/approvals")


class CreateApprovalRequest(BaseModel):
    """Request to create an approval request."""

    run_id: UUID
    agent_id: UUID
    agent_version_id: UUID
    tool_id: UUID
    arguments: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None


class DecisionRequest(BaseModel):
    """Request to approve or deny."""

    decided_by: str


class ApprovalResponse(BaseModel):
    """Approval request response."""

    id: UUID
    run_id: UUID
    agent_id: UUID
    agent_version_id: UUID
    tool_id: UUID
    arguments: dict[str, Any]
    reason: str | None
    status: str
    decided_by: str | None

    model_config = {"from_attributes": True}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_approval_request(
    request: CreateApprovalRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> ApprovalResponse:
    """Create a new approval request for a tool call."""
    service = ApprovalService(session, user_ctx)
    approval = await service.create_request(
        run_id=str(request.run_id),
        agent_id=str(request.agent_id),
        agent_version_id=str(request.agent_version_id),
        tool_id=str(request.tool_id),
        arguments=request.arguments,
        reason=request.reason,
    )
    await session.commit()
    return ApprovalResponse.model_validate(approval)


@router.get("/pending")
async def list_pending(
    agent_id: UUID | None = None,
    run_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> list[ApprovalResponse]:
    """List pending approval requests."""
    service = ApprovalService(session, user_ctx)
    requests = await service.list_pending(
        agent_id=str(agent_id) if agent_id else None,
        run_id=str(run_id) if run_id else None,
        limit=limit,
        offset=offset,
    )
    return [ApprovalResponse.model_validate(r) for r in requests]


@router.get("/{request_id}")
async def get_approval_request(
    request_id: UUID,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> ApprovalResponse:
    """Get an approval request by ID."""
    service = ApprovalService(session, user_ctx)
    approval = await service.get_request(str(request_id))
    if approval is None:
        raise HTTPException(status_code=404, detail="Approval request not found")
    return ApprovalResponse.model_validate(approval)


@router.post("/{request_id}/approve")
async def approve_request(
    request_id: UUID,
    request: DecisionRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> ApprovalResponse:
    """Approve a pending request."""
    service = ApprovalService(session, user_ctx)
    try:
        approval = await service.approve(str(request_id), request.decided_by)
        await session.commit()
        return ApprovalResponse.model_validate(approval)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/{request_id}/deny")
async def deny_request(
    request_id: UUID,
    request: DecisionRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> ApprovalResponse:
    """Deny a pending request."""
    service = ApprovalService(session, user_ctx)
    try:
        approval = await service.deny(str(request_id), request.decided_by)
        await session.commit()
        return ApprovalResponse.model_validate(approval)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/process-expired")
async def process_expired(
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> dict[str, int]:
    """Process and auto-deny expired approval requests."""
    service = ApprovalService(session, user_ctx)
    count = await service.process_expired()
    await session.commit()
    return {"auto_denied": count}
