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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
