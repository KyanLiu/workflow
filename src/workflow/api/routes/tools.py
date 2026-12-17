"""Tool API routes."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.api.dependencies import get_session, get_user_context
from workflow.application.registry import ToolService
from workflow.domain.models import ApprovalPolicy
from workflow.domain.protocols import UserContext

router = APIRouter(prefix="/tools")


class CreateToolPackRequest(BaseModel):
    """Request to create a tool pack."""

    name: str
    description: str | None = None


class CreateToolRequest(BaseModel):
    """Request to create a tool."""

    name: str
    description: str | None = None
    schema_: dict[str, Any] = Field(default_factory=dict, alias="schema")
    is_read_only: bool = False

    model_config = {"populate_by_name": True}


class CreateBindingRequest(BaseModel):
    """Request to create a tool binding."""

    agent_version_id: UUID
    tool_id: UUID
    approval_policy: str | None = None  # 'none' or 'required'


class ToolPackResponse(BaseModel):
    """Tool pack response."""

    id: UUID
    name: str
    description: str | None

    model_config = {"from_attributes": True}


class ToolResponse(BaseModel):
    """Tool response."""

    id: UUID
    tool_pack_id: UUID
    name: str
    description: str | None
    schema_: dict[str, Any] = Field(alias="schema")
    is_read_only: bool

    model_config = {"from_attributes": True, "populate_by_name": True}


class BindingResponse(BaseModel):
    """Tool binding response."""

    id: UUID
    agent_version_id: UUID
    tool_id: UUID
    approval_policy: str

    model_config = {"from_attributes": True}


# Tool Packs


@router.post("/packs", status_code=status.HTTP_201_CREATED)
async def create_tool_pack(
    request: CreateToolPackRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> ToolPackResponse:
    """Create a new tool pack."""
    service = ToolService(session, user_ctx)
    pack = await service.create_tool_pack(
        name=request.name,
        description=request.description,
    )
    await session.commit()
    return ToolPackResponse.model_validate(pack)


@router.get("/packs")
async def list_tool_packs(
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> list[ToolPackResponse]:
    """List all tool packs."""
    service = ToolService(session, user_ctx)
    packs = await service.list_tool_packs(limit=limit, offset=offset)
    return [ToolPackResponse.model_validate(p) for p in packs]


@router.get("/packs/{pack_id}")
async def get_tool_pack(
    pack_id: UUID,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> ToolPackResponse:
    """Get a tool pack by ID."""
    service = ToolService(session, user_ctx)
    pack = await service.get_tool_pack(str(pack_id))
    if pack is None:
        raise HTTPException(status_code=404, detail="Tool pack not found")
    return ToolPackResponse.model_validate(pack)


# Tools


@router.post("/packs/{pack_id}/tools", status_code=status.HTTP_201_CREATED)
async def create_tool(
    pack_id: UUID,
    request: CreateToolRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> ToolResponse:
    """Create a new tool within a pack."""
    service = ToolService(session, user_ctx)
    try:
        tool = await service.create_tool(
            tool_pack_id=str(pack_id),
            name=request.name,
            description=request.description,
            schema=request.schema_,
            is_read_only=request.is_read_only,
        )
        await session.commit()
        return ToolResponse.model_validate(tool)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/packs/{pack_id}/tools")
async def list_tools(
    pack_id: UUID,
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> list[ToolResponse]:
    """List all tools in a pack."""
    service = ToolService(session, user_ctx)
    tools = await service.list_tools(str(pack_id), limit=limit, offset=offset)
    return [ToolResponse.model_validate(t) for t in tools]


@router.get("/{tool_id}")
async def get_tool(
    tool_id: UUID,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> ToolResponse:
    """Get a tool by ID."""
    service = ToolService(session, user_ctx)
    tool = await service.get_tool(str(tool_id))
    if tool is None:
        raise HTTPException(status_code=404, detail="Tool not found")
    return ToolResponse.model_validate(tool)


# Bindings


@router.post("/bindings", status_code=status.HTTP_201_CREATED)
async def create_binding(
    request: CreateBindingRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> BindingResponse:
    """Create a binding between an agent version and a tool."""
    service = ToolService(session, user_ctx)

    approval_policy = None
    if request.approval_policy is not None:
        try:
            approval_policy = ApprovalPolicy(request.approval_policy)
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid approval_policy: {request.approval_policy}",
            )

    try:
        binding = await service.create_binding(
            agent_version_id=str(request.agent_version_id),
            tool_id=str(request.tool_id),
            approval_policy=approval_policy,
        )
        await session.commit()
        return BindingResponse.model_validate(binding)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
