"""Secret API routes."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.api.dependencies import get_session, get_user_context
from workflow.application.registry import SecretService
from workflow.domain.models import SecretScope
from workflow.domain.protocols import UserContext

router = APIRouter(prefix="/secrets")


class CreateSecretRequest(BaseModel):
    """Request to create a secret."""

    name: str
    value: str
    scope: str = "global"  # 'global', 'tool_pack', 'agent'
    scope_id: UUID | None = None


class RotateSecretRequest(BaseModel):
    """Request to rotate a secret."""

    value: str


class SecretResponse(BaseModel):
    """Secret response (never includes value)."""

    id: UUID
    name: str
    scope: str
    scope_id: UUID | None
    current_version: int

    model_config = {"from_attributes": True}


class SecretVersionResponse(BaseModel):
    """Secret version response (never includes value)."""

    id: UUID
    secret_id: UUID
    version: int
    value_digest: str  # SHA-256 for verification

    model_config = {"from_attributes": True}


class SecretValueResponse(BaseModel):
    """Response when reading a secret value."""

    value: str


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_secret(
    request: CreateSecretRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> SecretResponse:
    """Create a new secret."""
    service = SecretService(session, user_ctx)

    try:
        scope = SecretScope(request.scope)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid scope: {request.scope}",
        )

    try:
        secret = await service.create_secret(
            name=request.name,
            value=request.value,
            scope=scope,
            scope_id=str(request.scope_id) if request.scope_id else None,
        )
        await session.commit()
        return SecretResponse.model_validate(secret)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("")
async def list_secrets(
    scope: str | None = None,
    scope_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> list[SecretResponse]:
    """List secrets, optionally filtered by scope."""
    service = SecretService(session, user_ctx)

    scope_enum = None
    if scope is not None:
        try:
            scope_enum = SecretScope(scope)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid scope: {scope}")

    secrets = await service.list_secrets(
        scope=scope_enum,
        scope_id=str(scope_id) if scope_id else None,
        limit=limit,
        offset=offset,
    )
    return [SecretResponse.model_validate(s) for s in secrets]


@router.get("/{secret_id}")
async def get_secret(
    secret_id: UUID,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> SecretResponse:
    """Get a secret by ID (metadata only, not value)."""
    service = SecretService(session, user_ctx)
    secret = await service.get_secret(str(secret_id))
    if secret is None:
        raise HTTPException(status_code=404, detail="Secret not found")
    return SecretResponse.model_validate(secret)


@router.get("/{secret_id}/value")
async def read_secret_value(
    secret_id: UUID,
    version: int | None = None,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> SecretValueResponse:
    """Read a secret's decrypted value (audited)."""
    service = SecretService(session, user_ctx)
    try:
        value = await service.read_secret(str(secret_id), version=version)
        await session.commit()  # Commit audit entry
        return SecretValueResponse(value=value)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{secret_id}/rotate")
async def rotate_secret(
    secret_id: UUID,
    request: RotateSecretRequest,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> SecretVersionResponse:
    """Rotate a secret to a new value."""
    service = SecretService(session, user_ctx)
    try:
        version = await service.rotate_secret(str(secret_id), request.value)
        await session.commit()
        return SecretVersionResponse.model_validate(version)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/{secret_id}/versions")
async def list_secret_versions(
    secret_id: UUID,
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_session),
    user_ctx: UserContext = Depends(get_user_context),
) -> list[SecretVersionResponse]:
    """List all versions of a secret."""
    service = SecretService(session, user_ctx)
    versions = await service.list_versions(str(secret_id), limit=limit, offset=offset)
    return [SecretVersionResponse.model_validate(v) for v in versions]
