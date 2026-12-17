"""Agent API routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.api.dependencies import get_session, get_user_context
from workflow.application.registry import AgentService
from workflow.domain.protocols import UserContext

router = APIRouter(prefix="/agents")


class CreateAgentRequest(BaseModel):
    """Request to create a new agent."""

    name: str
    system_prompt: str
    model: str
    description: str | None = None
    sync_budget: int = 25
    async_budget: int = 80
    config: dict[str, Any] = Field(default_factory=dict)


class SaveVersionRequest(BaseModel):
    """Request to save a new agent version."""

    system_prompt: str
    model: str
    sync_budget: int = 25
    async_budget: int = 80
    config: dict[str, Any] = Field(default_factory=dict)
    activate: bool = True


class AgentResponse(BaseModel):
    """Agent response."""

    id: UUID
    name: str
    description: str | None
    active_version_id: UUID | None

    model_config = {"from_attributes": True}


class AgentVersionResponse(BaseModel):
    """Agent version response."""

    id: UUID
    agent_id: UUID
    version: int
    system_prompt: str
    model: str
    sync_budget: int
    async_budget: int
    config: dict[str, Any]
    reverted_from_version_id: UUID | None

    model_config = {"from_attributes": True}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_agent(
    request: CreateAgentRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> AgentResponse:
    """Create a new agent with its initial version."""
    service = AgentService(session, user_ctx)
    agent = await service.create_agent(
        name=request.name,
        system_prompt=request.system_prompt,
        model=request.model,
        description=request.description,
        sync_budget=request.sync_budget,
        async_budget=request.async_budget,
        config=request.config,
    )
    await session.commit()
    return AgentResponse.model_validate(agent)


@router.get("")
async def list_agents(
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> list[AgentResponse]:
    """List all agents."""
    service = AgentService(session, user_ctx)
    agents = await service.list_agents(limit=limit, offset=offset)
    return [AgentResponse.model_validate(a) for a in agents]


@router.get("/{agent_id}")
async def get_agent(
    agent_id: UUID,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> AgentResponse:
    """Get an agent by ID."""
    service = AgentService(session, user_ctx)
    agent = await service.get_agent(str(agent_id))
    if agent is None:
        raise HTTPException(status_code=404, detail="Agent not found")
    return AgentResponse.model_validate(agent)


@router.get("/{agent_id}/versions")
async def list_versions(
    agent_id: UUID,
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> list[AgentVersionResponse]:
    """List all versions of an agent."""
    service = AgentService(session, user_ctx)
    versions = await service.list_versions(str(agent_id), limit=limit, offset=offset)
    return [AgentVersionResponse.model_validate(v) for v in versions]


@router.post("/{agent_id}/versions", status_code=status.HTTP_201_CREATED)
async def save_version(
    agent_id: UUID,
    request: SaveVersionRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> AgentVersionResponse:
    """Save a new version of an agent's configuration."""
    service = AgentService(session, user_ctx)
    try:
        version = await service.save_version(
            agent_id=str(agent_id),
            system_prompt=request.system_prompt,
            model=request.model,
            sync_budget=request.sync_budget,
            async_budget=request.async_budget,
            config=request.config,
            activate=request.activate,
        )
        await session.commit()
        return AgentVersionResponse.model_validate(version)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{agent_id}/revert/{version_id}")
async def revert_to_version(
    agent_id: UUID,
    version_id: UUID,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> AgentVersionResponse:
    """Revert an agent to a previous version."""
    service = AgentService(session, user_ctx)
    try:
        version = await service.revert_to_version(str(agent_id), str(version_id))
        await session.commit()
        return AgentVersionResponse.model_validate(version)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
