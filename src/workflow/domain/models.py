"""Domain models - core entities and value objects."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class Role(str, Enum):
    """Message role in a conversation."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"
    TOOL = "tool"


class Message(BaseModel):
    """A single message in a conversation thread."""

    role: Role
    content: str
    name: str | None = None
    tool_call_id: str | None = None
    tool_calls: list[dict[str, Any]] | None = None

    model_config = {"frozen": True}


class Thread(BaseModel):
    """A conversation thread."""

    id: UUID
    owner_id: str
    tenant_id: str
    title: str | None = None
    metadata_: dict[str, Any] = Field(default_factory=dict, alias="metadata")
    created_at: datetime
    updated_at: datetime

    model_config = {"populate_by_name": True}


class RunStatus(str, Enum):
    """Status of an orchestrator run."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Run(BaseModel):
    """A single orchestrator run within a thread."""

    id: UUID
    thread_id: UUID
    owner_id: str
    tenant_id: str
    status: RunStatus
    input_message: str
    output_message: str | None = None
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    duration_ms: int | None = None
    error: str | None = None
    trace_id: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class FeedbackScore(str, Enum):
    """Feedback score type."""

    POSITIVE = "positive"
    NEGATIVE = "negative"


class Feedback(BaseModel):
    """User feedback on a run."""

    id: UUID
    run_id: UUID
    owner_id: str
    tenant_id: str
    score: FeedbackScore
    comment: str | None = None
    created_at: datetime


class AuditKind(str, Enum):
    """Kind of audit log entry."""

    THREAD_CREATE = "thread_create"
    THREAD_UPDATE = "thread_update"
    THREAD_DELETE = "thread_delete"
    RUN_START = "run_start"
    RUN_COMPLETE = "run_complete"
    RUN_FAIL = "run_fail"
    FEEDBACK_CREATE = "feedback_create"
    SETTINGS_UPDATE = "settings_update"
    BACKUP_CREATE = "backup_create"
    BACKUP_RESTORE = "backup_restore"


class AuditEntry(BaseModel):
    """An immutable audit log entry."""

    id: int  # Monotonic sequence number
    owner_id: str
    tenant_id: str
    kind: AuditKind
    entity_type: str
    entity_id: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    model_config = {"frozen": True}


class Settings(BaseModel):
    """Platform settings with scope."""

    id: UUID
    scope: str  # 'global' for now, extensible to 'agent:{id}' etc.
    owner_id: str
    tenant_id: str
    langfuse_enabled: bool = False
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None
    audit_retention_days: int = 90
    trace_retention_days: int = 30
    created_at: datetime
    updated_at: datetime
