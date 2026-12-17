"""Chat service - main application service for conversations."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from workflow.application.audit import AuditWriter
from workflow.application.cost import CostCalculator
from workflow.application.events import EventMapper
from workflow.domain.models import AuditKind, Message, Role, RunStatus
from workflow.infrastructure.database.models import RunRow, ThreadRow

if TYPE_CHECKING:
    from workflow.domain.protocols import Tracer, TraceContext, UserContext
    from workflow.orchestrator.graph import OrchestratorGraph

logger = structlog.get_logger()


class ChatService:
    """
    Main chat service coordinating the orchestrator, storage, and tracing.

    Responsibilities:
    - Thread and run management
    - Per-conversation locking (one run at a time per thread)
    - Cost accounting
    - Audit logging
    - Trace management
    """

    def __init__(
        self,
        session: AsyncSession,
        orchestrator: OrchestratorGraph,
        tracer: Tracer,
        user_ctx: UserContext,
    ) -> None:
        self._session = session
        self._orchestrator = orchestrator
        self._tracer = tracer
        self._user_ctx = user_ctx
        self._cost_calc = CostCalculator()
        self._audit = AuditWriter(session)
        # Per-thread locks to prevent concurrent runs
        self._thread_locks: dict[str, asyncio.Lock] = {}

    def _get_thread_lock(self, thread_id: str) -> asyncio.Lock:
        """Get or create a lock for the given thread."""
        if thread_id not in self._thread_locks:
            self._thread_locks[thread_id] = asyncio.Lock()
        return self._thread_locks[thread_id]

    async def create_thread(
        self,
        title: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ThreadRow:
        """Create a new conversation thread."""
        thread_id = str(uuid4())
        now = datetime.now(timezone.utc)

        thread = ThreadRow(
            id=thread_id,
            owner_id=self._user_ctx.owner_id,
            tenant_id=self._user_ctx.tenant_id,
            title=title,
            metadata_=metadata or {},
            created_at=now,
            updated_at=now,
        )
        self._session.add(thread)

        await self._audit.write(
            self._user_ctx,
            AuditKind.THREAD_CREATE,
            "thread",
            thread_id,
            {"title": title},
            outbox_event_type="thread.created",
        )

        await self._session.flush()
        logger.info("thread_created", thread_id=thread_id, title=title)
        return thread

    async def get_thread(self, thread_id: str) -> ThreadRow | None:
        """Get a thread by ID."""
        result = await self._session.execute(
            select(ThreadRow).where(
                ThreadRow.id == thread_id,
                ThreadRow.owner_id == self._user_ctx.owner_id,
                ThreadRow.tenant_id == self._user_ctx.tenant_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_threads(
        self,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ThreadRow]:
        """List threads for the current user."""
        result = await self._session.execute(
            select(ThreadRow)
            .where(
                ThreadRow.owner_id == self._user_ctx.owner_id,
                ThreadRow.tenant_id == self._user_ctx.tenant_id,
            )
            .order_by(ThreadRow.updated_at.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(result.scalars().all())

    async def chat(
        self,
        thread_id: str,
        message: str,
    ) -> AsyncIterator[str]:
        """
        Send a message and stream the response.

        Uses per-thread locking to ensure only one run at a time.
        Yields tokens as they arrive from the model.
        """
        lock = self._get_thread_lock(thread_id)

        async with lock:
            # Verify thread exists and belongs to user
            thread = await self.get_thread(thread_id)
            if thread is None:
                raise ValueError(f"Thread {thread_id} not found")

            # Create run record
            run_id = str(uuid4())
            start_time = time.monotonic()
            now = datetime.now(timezone.utc)

            run = RunRow(
                id=run_id,
                thread_id=thread_id,
                owner_id=self._user_ctx.owner_id,
                tenant_id=self._user_ctx.tenant_id,
                status=RunStatus.RUNNING.value,
                input_message=message,
                created_at=now,
            )
            self._session.add(run)

            await self._audit.write(
                self._user_ctx,
                AuditKind.RUN_START,
                "run",
                run_id,
                {"thread_id": thread_id, "input_length": len(message)},
                outbox_event_type="run.started",
            )
            await self._session.flush()

            # Start trace
            trace_ctx = self._tracer.trace(
                "chat",
                input={"thread_id": thread_id, "message": message},
                metadata={"run_id": run_id},
            )
            run.trace_id = trace_ctx.trace_id

            # Collect response and usage
            full_response: list[str] = []
            total_input_tokens = 0
            total_output_tokens = 0
            model_name: str | None = None
            error_msg: str | None = None

            try:
                # Stream from orchestrator
                async for event in self._orchestrator.stream(
                    thread_id=thread_id,
                    message=Message(role=Role.USER, content=message),
                ):
                    mapped = EventMapper.map(event)

                    if EventMapper.is_streamable(mapped):
                        token = mapped.token
                        if token:
                            full_response.append(token)
                            yield token

                    # Capture usage from model end
                    if mapped.input_tokens is not None:
                        total_input_tokens += mapped.input_tokens
                    if mapped.output_tokens is not None:
                        total_output_tokens += mapped.output_tokens
                    if mapped.name and "Chat" in mapped.name:
                        model_name = mapped.name

                # Calculate cost
                if model_name:
                    # Normalize model name for cost lookup
                    cost = self._cost_calc.calculate(
                        self._orchestrator.model_name,
                        total_input_tokens,
                        total_output_tokens,
                    )
                else:
                    cost = self._cost_calc.calculate(
                        self._orchestrator.model_name,
                        total_input_tokens,
                        total_output_tokens,
                    )

                # Update run record
                duration_ms = int((time.monotonic() - start_time) * 1000)
                run.status = RunStatus.COMPLETED.value
                run.output_message = "".join(full_response)
                run.model = self._orchestrator.model_name
                run.input_tokens = cost.input_tokens
                run.output_tokens = cost.output_tokens
                run.cost_usd = cost.cost_usd
                run.duration_ms = duration_ms
                run.completed_at = datetime.now(timezone.utc)

                trace_ctx.set_output({
                    "response_length": len(run.output_message),
                    "tokens": {"input": cost.input_tokens, "output": cost.output_tokens},
                    "cost_usd": cost.cost_usd,
                })

                await self._audit.write(
                    self._user_ctx,
                    AuditKind.RUN_COMPLETE,
                    "run",
                    run_id,
                    {
                        "duration_ms": duration_ms,
                        "input_tokens": cost.input_tokens,
                        "output_tokens": cost.output_tokens,
                        "cost_usd": cost.cost_usd,
                    },
                    outbox_event_type="run.completed",
                )

                logger.info(
                    "run_completed",
                    run_id=run_id,
                    duration_ms=duration_ms,
                    tokens={"input": cost.input_tokens, "output": cost.output_tokens},
                    cost_usd=cost.cost_usd,
                )

            except Exception as e:
                error_msg = str(e)
                run.status = RunStatus.FAILED.value
                run.error = error_msg
                run.completed_at = datetime.now(timezone.utc)

                trace_ctx.set_error(e)

                await self._audit.write(
                    self._user_ctx,
                    AuditKind.RUN_FAIL,
                    "run",
                    run_id,
                    {"error": error_msg},
                    outbox_event_type="run.failed",
                )

                logger.error("run_failed", run_id=run_id, error=error_msg)
                raise

            finally:
                trace_ctx.end()
                self._tracer.flush()

                # Update thread's updated_at
                thread.updated_at = datetime.now(timezone.utc)
                await self._session.flush()
