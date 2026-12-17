"""Chat endpoint with SSE streaming."""

from __future__ import annotations

import json
from typing import AsyncGenerator

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from workflow.api.dependencies import CurrentUser, DbSession, TracerDep, AppSettings
from workflow.application.services import ChatService
from workflow.orchestrator.graph import OrchestratorGraph

router = APIRouter()


class ChatRequest(BaseModel):
    """Chat request body."""

    thread_id: str
    message: str


class ChatResponse(BaseModel):
    """Non-streaming chat response."""

    thread_id: str
    message: str
    run_id: str | None = None


async def stream_chat_events(
    service: ChatService,
    thread_id: str,
    message: str,
) -> AsyncGenerator[dict[str, str], None]:
    """Generate SSE events from the chat stream."""
    try:
        async for token in service.chat(thread_id, message):
            yield {
                "event": "token",
                "data": json.dumps({"token": token}),
            }
        yield {
            "event": "done",
            "data": json.dumps({"status": "completed"}),
        }
    except ValueError as e:
        yield {
            "event": "error",
            "data": json.dumps({"error": str(e)}),
        }
    except Exception as e:
        yield {
            "event": "error",
            "data": json.dumps({"error": str(e)}),
        }


@router.post("/chat")
async def chat(
    body: ChatRequest,
    request: Request,
    session: DbSession,
    user: CurrentUser,
    tracer: TracerDep,
    settings: AppSettings,
) -> EventSourceResponse:
    """
    Send a message and stream the response via SSE.

    Events:
    - token: A single token from the model response
    - done: Stream completed successfully
    - error: An error occurred
    """
    # Create model
    from langchain_anthropic import ChatAnthropic

    model = ChatAnthropic(
        model=settings.model.name,
        api_key=settings.model.api_key,
        max_tokens=settings.model.max_tokens,
        temperature=settings.model.temperature,
    )

    # Create orchestrator (no checkpointer for now - piece 1 uses in-memory)
    orchestrator = OrchestratorGraph(model=model)

    # Create service
    service = ChatService(
        session=session,
        orchestrator=orchestrator,
        tracer=tracer,
        user_ctx=user,
    )

    return EventSourceResponse(
        stream_chat_events(service, body.thread_id, body.message),
        media_type="text/event-stream",
    )
