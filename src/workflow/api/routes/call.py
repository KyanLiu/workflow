"""Scaffolded /v1/call/{agent_id} endpoint - 404s until piece 2."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

router = APIRouter()


@router.post("/call/{agent_id}")
async def call_agent(agent_id: str) -> None:
    """
    Call a specific agent directly (bypassing orchestrator).

    This endpoint is scaffolded for piece 1 and returns 404.
    Piece 2 will add agent registry and implement this endpoint.
    """
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"Agent registry not available. Agent '{agent_id}' cannot be called until piece 2 lands.",
    )
