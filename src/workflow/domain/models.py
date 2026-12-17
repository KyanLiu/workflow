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
    # Registry events
    AGENT_CREATE = "agent_create"
    VERSION_SAVE = "version_save"
    VERSION_PROMOTE = "version_promote"
    VERSION_REVERT = "version_revert"
    TOOL_PACK_CREATE = "tool_pack_create"
    TOOL_CREATE = "tool_create"
    BINDING_CREATE = "binding_create"
    SECRET_CREATE = "secret_create"
    SECRET_ROTATE = "secret_rotate"
    SECRET_READ = "secret_read"
    APPROVAL_PENDING = "approval_pending"
    APPROVAL_APPROVED = "approval_approved"
    APPROVAL_DENIED = "approval_denied"
    APPROVAL_AUTO_DENIED = "approval_auto_denied"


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
    approval_auto_deny_days: int = 7
    created_at: datetime
    updated_at: datetime


# =============================================================================
# Registry models - agents, tools, secrets, approvals
# =============================================================================


class Agent(BaseModel):
    """An agent entity (top-only: no kind field)."""

    id: UUID
    owner_id: str
    tenant_id: str
    name: str
    description: str | None = None
    active_version_id: UUID | None = None
    created_at: datetime
    updated_at: datetime


class AgentVersion(BaseModel):
    """A versioned agent configuration."""

    id: UUID
    agent_id: UUID
    owner_id: str
    tenant_id: str
    version: int
    system_prompt: str
    model: str
    sync_budget: int = 25
    async_budget: int = 80
    config: dict[str, Any] = Field(default_factory=dict)
    reverted_from_version_id: UUID | None = None
    created_at: datetime
    created_by: str = "system"


class ToolPack(BaseModel):
    """A group of related tools."""

    id: UUID
    owner_id: str
    tenant_id: str
    name: str
    description: str | None = None
    created_at: datetime
    updated_at: datetime


class Tool(BaseModel):
    """An individual tool within a pack."""

    id: UUID
    tool_pack_id: UUID
    owner_id: str
    tenant_id: str
    name: str
    description: str | None = None
    schema_: dict[str, Any] = Field(default_factory=dict, alias="schema")
    is_read_only: bool = False
    created_at: datetime
    updated_at: datetime

    model_config = {"populate_by_name": True}


class ApprovalPolicy(str, Enum):
    """Approval policy for tool bindings."""

    NONE = "none"  # No approval needed
    REQUIRED = "required"  # Must approve (default for writes)


class AgentToolBinding(BaseModel):
    """Binding between an agent version and a tool."""

    id: UUID
    agent_version_id: UUID
    tool_id: UUID
    owner_id: str
    tenant_id: str
    approval_policy: ApprovalPolicy = ApprovalPolicy.REQUIRED
    created_at: datetime


class SecretScope(str, Enum):
    """Scope for a secret."""

    GLOBAL = "global"
    TOOL_PACK = "tool_pack"
    AGENT = "agent"


class Secret(BaseModel):
    """A secret with scope and versioning."""

    id: UUID
    owner_id: str
    tenant_id: str
    name: str
    scope: SecretScope = SecretScope.GLOBAL
    scope_id: UUID | None = None
    current_version: int = 1
    created_at: datetime
    updated_at: datetime


class SecretVersion(BaseModel):
    """A versioned secret value."""

    id: UUID
    secret_id: UUID
    owner_id: str
    tenant_id: str
    version: int
    # encrypted_value not exposed in domain model - handled at infrastructure
    value_digest: str  # SHA-256 for audit
    created_at: datetime
    created_by: str = "system"


class ApprovalStatus(str, Enum):
    """Status of an approval request."""

    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    AUTO_DENIED = "auto_denied"


class ApprovalRequest(BaseModel):
    """A pending approval request for a tool call."""

    id: UUID
    owner_id: str
    tenant_id: str
    run_id: UUID
    agent_id: UUID
    agent_version_id: UUID
    tool_id: UUID
    arguments: dict[str, Any] = Field(default_factory=dict)
    reason: str | None = None
    status: ApprovalStatus = ApprovalStatus.PENDING
    decided_at: datetime | None = None
    decided_by: str | None = None
    auto_deny_at: datetime
    created_at: datetime
