"""API dependencies - dependency injection for routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, AsyncGenerator, cast

from fastapi import Depends, Header, HTTPException, Request, status

from workflow.infrastructure import get_settings
from workflow.infrastructure.auth import StaticTokenAuth, StaticUserContext
from workflow.infrastructure.database import get_session

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from workflow.domain.protocols import Tracer, UserContext
    from workflow.infrastructure.config import Settings


async def get_db_session(request: Request) -> AsyncGenerator[AsyncSession, None]:
    """Get a database session from the app state."""
    factory = request.app.state.session_factory
    async with get_session(factory) as session:
        yield session


def get_tracer(request: Request) -> Tracer:
    """Get the tracer from app state."""
    return cast("Tracer", request.app.state.tracer)


def get_app_settings(request: Request) -> Settings:
    """Get settings from app state."""
    return cast("Settings", request.app.state.settings)


async def get_auth(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> StaticTokenAuth:
    """Get the auth adapter."""
    settings = get_app_settings(request)
    return StaticTokenAuth(settings.auth)


async def get_current_user(
    auth: Annotated[StaticTokenAuth, Depends(get_auth)],
    authorization: Annotated[str | None, Header()] = None,
) -> StaticUserContext:
    """
    Validate the bearer token and return the user context.

    For single-user deployment, any valid static token works.
    """
    if authorization is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Extract token from "Bearer <token>"
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = parts[1]
    user_ctx = await auth.validate_token(token)

    if user_ctx is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user_ctx


# Type aliases for cleaner route signatures
DbSession = Annotated[AsyncSession, Depends(get_db_session)]
CurrentUser = Annotated[StaticUserContext, Depends(get_current_user)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]
TracerDep = Annotated[Tracer, Depends(get_tracer)]
