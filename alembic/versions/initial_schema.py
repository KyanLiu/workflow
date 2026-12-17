"""Initial schema: threads, runs, feedback, audit_log, outbox, settings.

Revision ID: initial_schema
Revises: 
Create Date: 2024-12-16

"""
from __future__ import annotations

from typing import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Threads table
    op.create_table(
        "threads",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("title", sa.String(500), nullable=True),
        sa.Column("metadata", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_threads_owner_tenant", "threads", ["owner_id", "tenant_id"])
    op.create_index("ix_threads_created_at", "threads", ["created_at"])

    # Runs table
    op.create_table(
        "runs",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("thread_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("status", sa.String(50), nullable=False, server_default="pending"),
        sa.Column("input_message", sa.Text, nullable=False),
        sa.Column("output_message", sa.Text, nullable=True),
        sa.Column("model", sa.String(255), nullable=True),
        sa.Column("input_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer, nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float, nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer, nullable=True),
        sa.Column("error", sa.Text, nullable=True),
        sa.Column("trace_id", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_runs_thread_id", "runs", ["thread_id"])
    op.create_index("ix_runs_owner_tenant", "runs", ["owner_id", "tenant_id"])
    op.create_index("ix_runs_status", "runs", ["status"])
    op.create_index("ix_runs_created_at", "runs", ["created_at"])

    # Feedback table
    op.create_table(
        "feedback",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("score", sa.String(50), nullable=False),
        sa.Column("comment", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_feedback_run_id", "feedback", ["run_id"])
    op.create_index("ix_feedback_owner_tenant", "feedback", ["owner_id", "tenant_id"])

    # Audit log table - append-only with separate retention
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("kind", sa.String(100), nullable=False),
        sa.Column("entity_type", sa.String(100), nullable=False),
        sa.Column("entity_id", sa.String(255), nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_audit_log_owner_tenant", "audit_log", ["owner_id", "tenant_id"])
    op.create_index("ix_audit_log_kind", "audit_log", ["kind"])
    op.create_index("ix_audit_log_entity", "audit_log", ["entity_type", "entity_id"])
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])

    # Outbox table - transactional outbox pattern
    op.create_table(
        "outbox",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("payload", postgresql.JSONB, nullable=False),
        sa.Column("audit_log_id", sa.BigInteger, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_outbox_unprocessed",
        "outbox",
        ["processed_at"],
        postgresql_where=sa.text("processed_at IS NULL"),
    )

    # Settings table - configuration by scope
    op.create_table(
        "settings",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("scope", sa.String(255), nullable=False, unique=True, server_default="global"),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("langfuse_enabled", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("langfuse_public_key", sa.String(255), nullable=True),
        sa.Column("langfuse_secret_key", sa.String(255), nullable=True),
        sa.Column("langfuse_host", sa.String(500), nullable=True),
        sa.Column("audit_retention_days", sa.Integer, nullable=False, server_default="90"),
        sa.Column("trace_retention_days", sa.Integer, nullable=False, server_default="30"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # Insert default global settings row
    op.execute(
        """
        INSERT INTO settings (id, scope, owner_id, tenant_id)
        VALUES (gen_random_uuid(), 'global', 'owner_default', 'tenant_default')
        """
    )


def downgrade() -> None:
    op.drop_table("settings")
    op.drop_index("ix_outbox_unprocessed", table_name="outbox")
    op.drop_table("outbox")
    op.drop_index("ix_audit_log_created_at", table_name="audit_log")
    op.drop_index("ix_audit_log_entity", table_name="audit_log")
    op.drop_index("ix_audit_log_kind", table_name="audit_log")
    op.drop_index("ix_audit_log_owner_tenant", table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_index("ix_feedback_owner_tenant", table_name="feedback")
    op.drop_index("ix_feedback_run_id", table_name="feedback")
    op.drop_table("feedback")
    op.drop_index("ix_runs_created_at", table_name="runs")
    op.drop_index("ix_runs_status", table_name="runs")
    op.drop_index("ix_runs_owner_tenant", table_name="runs")
    op.drop_index("ix_runs_thread_id", table_name="runs")
    op.drop_table("runs")
    op.drop_index("ix_threads_created_at", table_name="threads")
    op.drop_index("ix_threads_owner_tenant", table_name="threads")
    op.drop_table("threads")
