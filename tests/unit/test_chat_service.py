"""Unit tests for ChatService composition and per-conversation lock."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class MockUserContext:
    """Mock user context for testing."""

    owner_id = "test-owner"
    tenant_id = "test-tenant"


class TestChatServiceComposition:
    """Tests for ChatService dependency composition."""

    def test_service_requires_all_dependencies(self) -> None:
        """ChatService requires session, orchestrator, tracer, and user_ctx."""
        from workflow.application.services import ChatService

        # These are the required init parameters
        # We just verify the class expects them
        import inspect

        sig = inspect.signature(ChatService.__init__)
        params = list(sig.parameters.keys())

        assert "session" in params
        assert "orchestrator" in params
        assert "tracer" in params
        assert "user_ctx" in params

    def test_service_initializes_cost_calculator(self) -> None:
        """ChatService initializes its own CostCalculator."""
        from workflow.application.services import ChatService
        from workflow.application.cost import CostCalculator

        session = AsyncMock()
        orchestrator = MagicMock()
        tracer = MagicMock()
        user_ctx = MockUserContext()

        service = ChatService(session, orchestrator, tracer, user_ctx)

        assert hasattr(service, "_cost_calc")
        assert isinstance(service._cost_calc, CostCalculator)

    def test_service_initializes_audit_writer(self) -> None:
        """ChatService initializes its own AuditWriter."""
        from workflow.application.services import ChatService
        from workflow.application.audit import AuditWriter

        session = AsyncMock()
        orchestrator = MagicMock()
        tracer = MagicMock()
        user_ctx = MockUserContext()

        service = ChatService(session, orchestrator, tracer, user_ctx)

        assert hasattr(service, "_audit")
        assert isinstance(service._audit, AuditWriter)


class TestPerConversationLock:
    """Tests for per-conversation locking in ChatService."""

    def test_service_has_thread_locks_dict(self) -> None:
        """ChatService maintains a dict of per-thread locks."""
        from workflow.application.services import ChatService

        session = AsyncMock()
        orchestrator = MagicMock()
        tracer = MagicMock()
        user_ctx = MockUserContext()

        service = ChatService(session, orchestrator, tracer, user_ctx)

        assert hasattr(service, "_thread_locks")
        assert isinstance(service._thread_locks, dict)

    def test_get_thread_lock_creates_new_lock(self) -> None:
        """_get_thread_lock creates a new lock for unknown thread."""
        from workflow.application.services import ChatService

        session = AsyncMock()
        orchestrator = MagicMock()
        tracer = MagicMock()
        user_ctx = MockUserContext()

        service = ChatService(session, orchestrator, tracer, user_ctx)

        lock1 = service._get_thread_lock("thread-1")
        assert isinstance(lock1, asyncio.Lock)
        assert "thread-1" in service._thread_locks

    def test_get_thread_lock_returns_same_lock(self) -> None:
        """_get_thread_lock returns the same lock for same thread."""
        from workflow.application.services import ChatService

        session = AsyncMock()
        orchestrator = MagicMock()
        tracer = MagicMock()
        user_ctx = MockUserContext()

        service = ChatService(session, orchestrator, tracer, user_ctx)

        lock1 = service._get_thread_lock("thread-1")
        lock2 = service._get_thread_lock("thread-1")

        assert lock1 is lock2

    def test_different_threads_get_different_locks(self) -> None:
        """Different threads get different locks."""
        from workflow.application.services import ChatService

        session = AsyncMock()
        orchestrator = MagicMock()
        tracer = MagicMock()
        user_ctx = MockUserContext()

        service = ChatService(session, orchestrator, tracer, user_ctx)

        lock1 = service._get_thread_lock("thread-1")
        lock2 = service._get_thread_lock("thread-2")

        assert lock1 is not lock2
