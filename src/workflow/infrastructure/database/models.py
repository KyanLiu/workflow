"""SQLAlchemy database models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all database models."""

    pass


class ThreadRow(Base):
    """Thread table - conversation threads."""

    __tablename__ = "threads"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_threads_owner_tenant", "owner_id", "tenant_id"),
        Index("ix_threads_created_at", "created_at"),
    )


class RunRow(Base):
    """Run table - orchestrator runs within threads."""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    thread_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    input_message: Mapped[str] = mapped_column(Text, nullable=False)
    output_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    model: Mapped[str | None] = mapped_column(String(255), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_runs_owner_tenant", "owner_id", "tenant_id"),
        Index("ix_runs_status", "status"),
        Index("ix_runs_created_at", "created_at"),
    )


class FeedbackRow(Base):
    """Feedback table - user feedback on runs."""

    __tablename__ = "feedback"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    run_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False, index=True)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    score: Mapped[str] = mapped_column(String(50), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_feedback_owner_tenant", "owner_id", "tenant_id"),
    )


class AuditLogRow(Base):
    """
    Audit log table - append-only immutable log.

    Uses a BIGSERIAL for monotonic sequence numbers.
    Has its own retention separate from traces.
    """

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    kind: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(255), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_audit_log_owner_tenant", "owner_id", "tenant_id"),
        Index("ix_audit_log_kind", "kind"),
        Index("ix_audit_log_entity", "entity_type", "entity_id"),
        Index("ix_audit_log_created_at", "created_at"),
    )


class OutboxRow(Base):
    """
    Outbox table - transactional outbox pattern.

    Used to couple audit log writes with state changes atomically.
    A background worker processes and deletes entries after delivery.
    """

    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    audit_log_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # Links to audit_log entry
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_outbox_unprocessed", "processed_at", postgresql_where=(processed_at.is_(None))),
    )


class SettingsRow(Base):
    """
    Settings table - platform configuration by scope.

    scope='global' is the single row for single-user deployment.
    Extensible to 'agent:{id}', 'tenant:{id}' etc.
    """

    __tablename__ = "settings"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    scope: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, default="global")
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    langfuse_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    langfuse_public_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    langfuse_secret_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    langfuse_host: Mapped[str | None] = mapped_column(String(500), nullable=True)
    audit_retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    trace_retention_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    approval_auto_deny_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


# =============================================================================
# Registry tables - agents, tools, secrets, approvals
# =============================================================================


class AgentRow(Base):
    """
    Agent table - the agent entity itself.

    Top-only shape: no kind enum. Sub-orchestrator schema deferred.
    """

    __tablename__ = "agents"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    active_version_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_agents_owner_tenant", "owner_id", "tenant_id"),
        Index("ix_agents_name", "tenant_id", "name", unique=True),
    )


class AgentVersionRow(Base):
    """
    Agent version table - versioned configuration.

    Rollback creates a new version pointing back to the reverted one.
    """

    __tablename__ = "agent_versions"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    agent_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(255), nullable=False)
    sync_budget: Mapped[int] = mapped_column(Integer, nullable=False, default=25)
    async_budget: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    reverted_from_version_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_by: Mapped[str] = mapped_column(String(255), nullable=False, default="system")

    __table_args__ = (
        Index("ix_agent_versions_agent_id", "agent_id"),
        Index("ix_agent_versions_agent_version", "agent_id", "version", unique=True),
        Index("ix_agent_versions_owner_tenant", "owner_id", "tenant_id"),
    )


class ToolPackRow(Base):
    """Tool pack table - groups of related tools."""

    __tablename__ = "tool_packs"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_tool_packs_owner_tenant", "owner_id", "tenant_id"),
        Index("ix_tool_packs_name", "tenant_id", "name", unique=True),
    )


class ToolRow(Base):
    """Tool table - individual tools within packs."""

    __tablename__ = "tools"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    tool_pack_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    schema_: Mapped[dict[str, Any]] = mapped_column("schema", JSONB, nullable=False, default=dict)
    is_read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_tools_tool_pack_id", "tool_pack_id"),
        Index("ix_tools_pack_name", "tool_pack_id", "name", unique=True),
        Index("ix_tools_owner_tenant", "owner_id", "tenant_id"),
    )


class AgentToolBindingRow(Base):
    """Agent tool binding table - which tools an agent version can use."""

    __tablename__ = "agent_tool_bindings"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    agent_version_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    tool_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    approval_policy: Mapped[str] = mapped_column(String(50), nullable=False, default="required")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_bindings_agent_version", "agent_version_id"),
        Index("ix_bindings_tool", "tool_id"),
        Index("ix_bindings_version_tool", "agent_version_id", "tool_id", unique=True),
        Index("ix_bindings_owner_tenant", "owner_id", "tenant_id"),
    )


class SecretRow(Base):
    """Secret table - secrets with scope and versioning."""

    __tablename__ = "secrets"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    scope: Mapped[str] = mapped_column(String(50), nullable=False, default="global")
    scope_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("ix_secrets_owner_tenant", "owner_id", "tenant_id"),
        Index("ix_secrets_name", "tenant_id", "name", unique=True),
        Index("ix_secrets_scope", "scope", "scope_id"),
    )


class SecretVersionRow(Base):
    """Secret version table - versioned encrypted values."""

    __tablename__ = "secret_versions"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    secret_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    encrypted_value: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    value_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_by: Mapped[str] = mapped_column(String(255), nullable=False, default="system")

    __table_args__ = (
        Index("ix_secret_versions_secret_id", "secret_id"),
        Index("ix_secret_versions_secret_version", "secret_id", "version", unique=True),
        Index("ix_secret_versions_owner_tenant", "owner_id", "tenant_id"),
    )


class ApprovalRequestRow(Base):
    """
    Approval request table - pending approval queue.

    Auto-denies after auto_deny_at (default: 7 days from creation).
    """

    __tablename__ = "approval_requests"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid4()))
    owner_id: Mapped[str] = mapped_column(String(255), nullable=False, default="owner_default")
    tenant_id: Mapped[str] = mapped_column(String(255), nullable=False, default="tenant_default")
    run_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    agent_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    agent_version_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    tool_id: Mapped[str] = mapped_column(UUID(as_uuid=False), nullable=False)
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), nullable=False, default="pending")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    auto_deny_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_approval_requests_owner_tenant", "owner_id", "tenant_id"),
        Index("ix_approval_requests_run", "run_id"),
        Index("ix_approval_requests_agent", "agent_id"),
        Index("ix_approval_requests_status", "status"),
    )
