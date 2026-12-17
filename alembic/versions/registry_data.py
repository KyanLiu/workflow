"""Registry data: agents, tools, secrets, approvals with versioning.

Revision ID: registry_data
Revises: initial_schema
Create Date: 2024-12-16

Top-only shape: no agent.kind, workflow, shared_context or composition bindings.
Those ship in a later piece when sub-orchestrator support is added.
"""
from __future__ import annotations

from typing import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "registry_data"
down_revision: str | None = "initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # =========================================================================
    # AGENTS - the entity itself (top-only: no kind enum)
    # =========================================================================
    op.create_table(
        "agents",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("active_version_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_agents_owner_tenant", "agents", ["owner_id", "tenant_id"])
    op.create_index("ix_agents_name", "agents", ["tenant_id", "name"], unique=True)

    # =========================================================================
    # AGENT_VERSIONS - versioned config with rollback support
    # =========================================================================
    op.create_table(
        "agent_versions",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("agent_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("system_prompt", sa.Text, nullable=False),
        sa.Column("model", sa.String(255), nullable=False),
        sa.Column("sync_budget", sa.Integer, nullable=False, server_default="25"),
        sa.Column("async_budget", sa.Integer, nullable=False, server_default="80"),
        sa.Column("config", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("reverted_from_version_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.String(255), nullable=False, server_default="system"),
    )
    op.create_index("ix_agent_versions_agent_id", "agent_versions", ["agent_id"])
    op.create_index("ix_agent_versions_agent_version", "agent_versions", ["agent_id", "version"], unique=True)
    op.create_index("ix_agent_versions_owner_tenant", "agent_versions", ["owner_id", "tenant_id"])
    op.create_foreign_key(
        "fk_agent_versions_agent_id",
        "agent_versions", "agents",
        ["agent_id"], ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_agent_versions_reverted_from",
        "agent_versions", "agent_versions",
        ["reverted_from_version_id"], ["id"],
        ondelete="SET NULL",
    )

    # Add FK from agents.active_version_id -> agent_versions.id
    op.create_foreign_key(
        "fk_agents_active_version",
        "agents", "agent_versions",
        ["active_version_id"], ["id"],
        ondelete="SET NULL",
    )

    # =========================================================================
    # TOOL_PACKS - groups of tools
    # =========================================================================
    op.create_table(
        "tool_packs",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_tool_packs_owner_tenant", "tool_packs", ["owner_id", "tenant_id"])
    op.create_index("ix_tool_packs_name", "tool_packs", ["tenant_id", "name"], unique=True)

    # =========================================================================
    # TOOLS - individual tools within packs
    # =========================================================================
    op.create_table(
        "tools",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("tool_pack_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("schema", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("is_read_only", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_tools_tool_pack_id", "tools", ["tool_pack_id"])
    op.create_index("ix_tools_pack_name", "tools", ["tool_pack_id", "name"], unique=True)
    op.create_index("ix_tools_owner_tenant", "tools", ["owner_id", "tenant_id"])
    op.create_foreign_key(
        "fk_tools_tool_pack_id",
        "tools", "tool_packs",
        ["tool_pack_id"], ["id"],
        ondelete="CASCADE",
    )

    # =========================================================================
    # AGENT_TOOL_BINDINGS - which tools an agent version can use
    # =========================================================================
    op.create_table(
        "agent_tool_bindings",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("agent_version_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("tool_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        # 'none' = no approval, 'required' = must approve (default for writes)
        sa.Column("approval_policy", sa.String(50), nullable=False, server_default="required"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_bindings_agent_version", "agent_tool_bindings", ["agent_version_id"])
    op.create_index("ix_bindings_tool", "agent_tool_bindings", ["tool_id"])
    op.create_index("ix_bindings_version_tool", "agent_tool_bindings", ["agent_version_id", "tool_id"], unique=True)
    op.create_index("ix_bindings_owner_tenant", "agent_tool_bindings", ["owner_id", "tenant_id"])
    op.create_foreign_key(
        "fk_bindings_agent_version",
        "agent_tool_bindings", "agent_versions",
        ["agent_version_id"], ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_bindings_tool",
        "agent_tool_bindings", "tools",
        ["tool_id"], ["id"],
        ondelete="CASCADE",
    )

    # =========================================================================
    # SECRETS - with scopes and versioning
    # =========================================================================
    op.create_table(
        "secrets",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("name", sa.String(255), nullable=False),
        # 'global', 'tool_pack', 'agent'
        sa.Column("scope", sa.String(50), nullable=False, server_default="global"),
        # NULL for global, UUID of tool_pack or agent for scoped
        sa.Column("scope_id", postgresql.UUID(as_uuid=False), nullable=True),
        sa.Column("current_version", sa.Integer, nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_secrets_owner_tenant", "secrets", ["owner_id", "tenant_id"])
    op.create_index("ix_secrets_name", "secrets", ["tenant_id", "name"], unique=True)
    op.create_index("ix_secrets_scope", "secrets", ["scope", "scope_id"])

    # =========================================================================
    # SECRET_VERSIONS - versioned values with digest for audit
    # =========================================================================
    op.create_table(
        "secret_versions",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("secret_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("version", sa.Integer, nullable=False),
        # Encrypted at rest - actual encryption handled at application layer
        sa.Column("encrypted_value", sa.LargeBinary, nullable=False),
        # SHA-256 digest for audit log - never log actual values
        sa.Column("value_digest", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("created_by", sa.String(255), nullable=False, server_default="system"),
    )
    op.create_index("ix_secret_versions_secret_id", "secret_versions", ["secret_id"])
    op.create_index("ix_secret_versions_secret_version", "secret_versions", ["secret_id", "version"], unique=True)
    op.create_index("ix_secret_versions_owner_tenant", "secret_versions", ["owner_id", "tenant_id"])
    op.create_foreign_key(
        "fk_secret_versions_secret_id",
        "secret_versions", "secrets",
        ["secret_id"], ["id"],
        ondelete="CASCADE",
    )

    # =========================================================================
    # APPROVAL_REQUESTS - pending approval queue
    # =========================================================================
    op.create_table(
        "approval_requests",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("owner_id", sa.String(255), nullable=False, server_default="owner_default"),
        sa.Column("tenant_id", sa.String(255), nullable=False, server_default="tenant_default"),
        sa.Column("run_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("agent_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("agent_version_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("tool_id", postgresql.UUID(as_uuid=False), nullable=False),
        sa.Column("arguments", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("reason", sa.Text, nullable=True),
        # 'pending', 'approved', 'denied', 'auto_denied'
        sa.Column("status", sa.String(50), nullable=False, server_default="pending"),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_by", sa.String(255), nullable=True),
        # Auto-deny after this time (default: created_at + 7 days)
        sa.Column("auto_deny_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_approval_requests_owner_tenant", "approval_requests", ["owner_id", "tenant_id"])
    op.create_index("ix_approval_requests_run", "approval_requests", ["run_id"])
    op.create_index("ix_approval_requests_agent", "approval_requests", ["agent_id"])
    op.create_index("ix_approval_requests_status", "approval_requests", ["status"])
    op.create_index(
        "ix_approval_requests_pending",
        "approval_requests",
        ["auto_deny_at"],
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_foreign_key(
        "fk_approval_requests_run",
        "approval_requests", "runs",
        ["run_id"], ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_approval_requests_agent",
        "approval_requests", "agents",
        ["agent_id"], ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_approval_requests_agent_version",
        "approval_requests", "agent_versions",
        ["agent_version_id"], ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_approval_requests_tool",
        "approval_requests", "tools",
        ["tool_id"], ["id"],
        ondelete="CASCADE",
    )

    # =========================================================================
    # LISTEN/NOTIFY - triggers for real-time registry refresh
    # =========================================================================

    # Notify function
    op.execute("""
        CREATE OR REPLACE FUNCTION notify_registry_change()
        RETURNS TRIGGER AS $$
        BEGIN
            PERFORM pg_notify(
                'registry_change',
                json_build_object(
                    'table', TG_TABLE_NAME,
                    'operation', TG_OP,
                    'tenant_id', COALESCE(NEW.tenant_id, OLD.tenant_id),
                    'id', COALESCE(NEW.id::text, OLD.id::text)
                )::text
            );
            RETURN COALESCE(NEW, OLD);
        END;
        $$ LANGUAGE plpgsql;
    """)

    # Trigger on agent_versions (new version saved)
    op.execute("""
        CREATE TRIGGER trg_agent_versions_notify
        AFTER INSERT OR UPDATE ON agent_versions
        FOR EACH ROW EXECUTE FUNCTION notify_registry_change();
    """)

    # Trigger on agents (active_version_id changed)
    op.execute("""
        CREATE TRIGGER trg_agents_notify
        AFTER UPDATE ON agents
        FOR EACH ROW
        WHEN (OLD.active_version_id IS DISTINCT FROM NEW.active_version_id)
        EXECUTE FUNCTION notify_registry_change();
    """)

    # Trigger on approval_requests (status changes)
    op.execute("""
        CREATE TRIGGER trg_approval_requests_notify
        AFTER INSERT OR UPDATE ON approval_requests
        FOR EACH ROW EXECUTE FUNCTION notify_registry_change();
    """)

    # Trigger on secrets (new or rotated)
    op.execute("""
        CREATE TRIGGER trg_secrets_notify
        AFTER INSERT OR UPDATE ON secrets
        FOR EACH ROW EXECUTE FUNCTION notify_registry_change();
    """)

    # =========================================================================
    # SETTINGS - add approval_auto_deny_days
    # =========================================================================
    op.add_column(
        "settings",
        sa.Column("approval_auto_deny_days", sa.Integer, nullable=False, server_default="7"),
    )


def downgrade() -> None:
    # Remove settings column
    op.drop_column("settings", "approval_auto_deny_days")

    # Drop triggers
    op.execute("DROP TRIGGER IF EXISTS trg_secrets_notify ON secrets;")
    op.execute("DROP TRIGGER IF EXISTS trg_approval_requests_notify ON approval_requests;")
    op.execute("DROP TRIGGER IF EXISTS trg_agents_notify ON agents;")
    op.execute("DROP TRIGGER IF EXISTS trg_agent_versions_notify ON agent_versions;")
    op.execute("DROP FUNCTION IF EXISTS notify_registry_change();")

    # Drop tables in reverse order of creation
    op.drop_table("approval_requests")
    op.drop_table("secret_versions")
    op.drop_table("secrets")
    op.drop_table("agent_tool_bindings")
    op.drop_table("tools")
    op.drop_table("tool_packs")

    # Drop FK from agents before dropping agent_versions
    op.drop_constraint("fk_agents_active_version", "agents", type_="foreignkey")

    op.drop_table("agent_versions")
    op.drop_table("agents")
