"""LISTEN/NOTIFY infrastructure for registry changes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

logger = structlog.get_logger()


@dataclass
class RegistryChange:
    """A registry change notification."""

    table: str
    operation: str  # INSERT, UPDATE, DELETE
    tenant_id: str
    entity_id: str


ChangeHandler = Callable[[RegistryChange], Any]


class RegistryNotifier:
    """
    Listens for PostgreSQL NOTIFY events on the registry_change channel.

    Uses a dedicated connection for LISTEN to avoid blocking queries.
    Dispatches changes to registered handlers.
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._handlers: list[ChangeHandler] = []
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._conn: AsyncConnection | None = None

    def add_handler(self, handler: ChangeHandler) -> None:
        """Register a handler for registry changes."""
        self._handlers.append(handler)

    def remove_handler(self, handler: ChangeHandler) -> None:
        """Unregister a handler."""
        self._handlers.remove(handler)

    async def start(self) -> None:
        """Start listening for notifications."""
        if self._running:
            return

        self._running = True
        self._task = asyncio.create_task(self._listen_loop())
        logger.info("registry_notifier_started")

    async def stop(self) -> None:
        """Stop listening for notifications."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        if self._conn:
            await self._conn.close()
            self._conn = None

        logger.info("registry_notifier_stopped")

    async def _listen_loop(self) -> None:
        """Main listen loop - reconnects on failure."""
        while self._running:
            try:
                await self._listen()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("registry_notifier_error")
                if self._running:
                    await asyncio.sleep(1)  # Backoff before reconnect

    async def _listen(self) -> None:
        """Listen for notifications on a dedicated connection."""
        # Get raw asyncpg connection for LISTEN support
        self._conn = await self._engine.connect()
        raw_conn = await self._conn.get_raw_connection()

        # asyncpg connection
        if raw_conn is None or raw_conn.dbapi_connection is None:
            raise RuntimeError("Failed to get raw database connection")
        asyncpg_conn = raw_conn.dbapi_connection

        # Set up notification handler
        def notification_handler(
            connection: Any,
            pid: int,
            channel: str,
            payload: str,
        ) -> None:
            try:
                data = json.loads(payload)
                change = RegistryChange(
                    table=data["table"],
                    operation=data["operation"],
                    tenant_id=data["tenant_id"],
                    entity_id=data["id"],
                )
                for handler in self._handlers:
                    try:
                        result = handler(change)
                        if asyncio.iscoroutine(result):
                            asyncio.create_task(result)
                    except Exception:
                        logger.exception("handler_error", handler=handler)
            except Exception:
                logger.exception("notification_parse_error", payload=payload)

        asyncpg_conn.add_listener("registry_change", notification_handler)

        try:
            # Execute LISTEN
            await self._conn.execute(text("LISTEN registry_change"))
            await self._conn.commit()

            logger.info("registry_notifier_listening")

            # Keep connection alive
            while self._running:
                await asyncio.sleep(1)
        finally:
            asyncpg_conn.remove_listener("registry_change", notification_handler)
            await self._conn.close()
            self._conn = None


class RegistryCache:
    """
    In-memory cache for registry data with NOTIFY-based invalidation.

    Caches agents, tools, and bindings per tenant.
    Invalidates on registry_change notifications.
    """

    def __init__(self) -> None:
        self._agents: dict[str, dict[str, Any]] = {}  # tenant_id -> agent_id -> data
        self._tools: dict[str, dict[str, Any]] = {}
        self._bindings: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()

    def handle_change(self, change: RegistryChange) -> None:
        """Handle a registry change notification by invalidating cache."""
        # For simplicity, invalidate entire tenant's cache for the table
        if change.table == "agents" or change.table == "agent_versions":
            self._agents.pop(change.tenant_id, None)
        elif change.table == "tools" or change.table == "tool_packs":
            self._tools.pop(change.tenant_id, None)
        elif change.table == "agent_tool_bindings":
            self._bindings.pop(change.tenant_id, None)

        logger.debug(
            "cache_invalidated",
            table=change.table,
            tenant_id=change.tenant_id,
        )

    async def get_agent(
        self,
        tenant_id: str,
        agent_id: str,
    ) -> dict[str, Any] | None:
        """Get cached agent data."""
        async with self._lock:
            tenant_cache = self._agents.get(tenant_id, {})
            return tenant_cache.get(agent_id)

    async def set_agent(
        self,
        tenant_id: str,
        agent_id: str,
        data: dict[str, Any],
    ) -> None:
        """Cache agent data."""
        async with self._lock:
            if tenant_id not in self._agents:
                self._agents[tenant_id] = {}
            self._agents[tenant_id][agent_id] = data

    async def get_tool(
        self,
        tenant_id: str,
        tool_id: str,
    ) -> dict[str, Any] | None:
        """Get cached tool data."""
        async with self._lock:
            tenant_cache = self._tools.get(tenant_id, {})
            return tenant_cache.get(tool_id)

    async def set_tool(
        self,
        tenant_id: str,
        tool_id: str,
        data: dict[str, Any],
    ) -> None:
        """Cache tool data."""
        async with self._lock:
            if tenant_id not in self._tools:
                self._tools[tenant_id] = {}
            self._tools[tenant_id][tool_id] = data

    async def clear_tenant(self, tenant_id: str) -> None:
        """Clear all cached data for a tenant."""
        async with self._lock:
            self._agents.pop(tenant_id, None)
            self._tools.pop(tenant_id, None)
            self._bindings.pop(tenant_id, None)

    async def clear_all(self) -> None:
        """Clear all cached data."""
        async with self._lock:
            self._agents.clear()
            self._tools.clear()
            self._bindings.clear()
