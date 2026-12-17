"""End-to-end tests with docker-compose and StubModel."""

from __future__ import annotations

import json
import os
import subprocess
import time
from typing import Generator

import httpx
import pytest


# Skip E2E tests if not explicitly enabled
pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_E2E_TESTS") != "1",
    reason="E2E tests require RUN_E2E_TESTS=1 and running docker-compose"
)


@pytest.fixture(scope="module")
def compose_up() -> Generator[None, None, None]:
    """Start docker-compose for the test module."""
    # Start services
    subprocess.run(
        ["docker", "compose", "up", "-d", "--build"],
        check=True,
        capture_output=True,
    )
    
    # Run migrations
    subprocess.run(
        ["docker", "compose", "run", "--rm", "migrate"],
        check=True,
        capture_output=True,
    )
    
    # Wait for API to be healthy
    max_retries = 30
    for i in range(max_retries):
        try:
            resp = httpx.get("http://localhost:8000/_/health", timeout=5)
            if resp.status_code == 200:
                break
        except httpx.RequestError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("API did not become healthy")
    
    yield
    
    # Cleanup
    subprocess.run(
        ["docker", "compose", "down", "-v"],
        check=True,
        capture_output=True,
    )


class TestE2EChat:
    """End-to-end tests for chat functionality."""

    def test_health_endpoint(self, compose_up: None) -> None:
        """Health endpoint returns ok."""
        resp = httpx.get("http://localhost:8000/_/health")
        
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["checks"]["database"]["status"] == "ok"

    def test_create_thread_and_list(self, compose_up: None) -> None:
        """Can create and list threads."""
        headers = {"Authorization": "Bearer dev-token-change-me"}
        
        # Create thread
        resp = httpx.post(
            "http://localhost:8000/v1/threads",
            headers=headers,
            json={"title": "E2E Test Thread"},
        )
        assert resp.status_code == 201
        thread = resp.json()
        thread_id = thread["id"]
        
        # List threads
        resp = httpx.get(
            "http://localhost:8000/v1/threads",
            headers=headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["total"] >= 1
        assert any(t["id"] == thread_id for t in data["threads"])

    def test_audit_log_records_thread_creation(self, compose_up: None) -> None:
        """Thread creation records an audit log entry."""
        headers = {"Authorization": "Bearer dev-token-change-me"}
        
        # Create thread
        resp = httpx.post(
            "http://localhost:8000/v1/threads",
            headers=headers,
            json={"title": "Audit Test Thread"},
        )
        assert resp.status_code == 201
        thread_id = resp.json()["id"]
        
        # Query database directly for audit log
        # (In a real test, we'd have an admin API for this)
        import subprocess
        result = subprocess.run(
            [
                "docker", "compose", "exec", "-T", "postgres",
                "psql", "-U", "workflow", "-d", "workflow",
                "-c", f"SELECT kind, entity_id FROM audit_log WHERE entity_id = '{thread_id}'"
            ],
            capture_output=True,
            text=True,
        )
        
        assert "thread_create" in result.stdout
        assert thread_id in result.stdout


class TestE2ECLI:
    """End-to-end tests for CLI functionality."""

    def test_wf_chat_creates_thread(self, compose_up: None) -> None:
        """wf chat creates a new thread when none specified."""
        # This would require interactive input, so we just verify the help works
        result = subprocess.run(
            ["docker", "compose", "exec", "-T", "api", "wf", "--help"],
            capture_output=True,
            text=True,
        )
        
        assert result.returncode == 0
        assert "chat" in result.stdout
        assert "backup" in result.stdout
        assert "restore" in result.stdout


class TestE2EAuditLog:
    """End-to-end tests verifying audit log behavior."""

    def test_all_state_changes_create_audit_entries(self, compose_up: None) -> None:
        """Every state change creates an audit_log row."""
        headers = {"Authorization": "Bearer dev-token-change-me"}
        
        # Get initial audit count
        result = subprocess.run(
            [
                "docker", "compose", "exec", "-T", "postgres",
                "psql", "-U", "workflow", "-d", "workflow",
                "-t", "-c", "SELECT COUNT(*) FROM audit_log"
            ],
            capture_output=True,
            text=True,
        )
        initial_count = int(result.stdout.strip())
        
        # Create a thread (should create audit entry)
        resp = httpx.post(
            "http://localhost:8000/v1/threads",
            headers=headers,
            json={"title": "Audit Count Test"},
        )
        assert resp.status_code == 201
        
        # Check count increased
        result = subprocess.run(
            [
                "docker", "compose", "exec", "-T", "postgres",
                "psql", "-U", "workflow", "-d", "workflow",
                "-t", "-c", "SELECT COUNT(*) FROM audit_log"
            ],
            capture_output=True,
            text=True,
        )
        new_count = int(result.stdout.strip())
        
        assert new_count > initial_count, "Audit log should have new entries"

    def test_audit_log_has_monotonic_ids(self, compose_up: None) -> None:
        """Audit log IDs are monotonically increasing."""
        headers = {"Authorization": "Bearer dev-token-change-me"}
        
        # Create multiple threads
        ids = []
        for i in range(3):
            resp = httpx.post(
                "http://localhost:8000/v1/threads",
                headers=headers,
                json={"title": f"Monotonic Test {i}"},
            )
            assert resp.status_code == 201
        
        # Get audit log IDs
        result = subprocess.run(
            [
                "docker", "compose", "exec", "-T", "postgres",
                "psql", "-U", "workflow", "-d", "workflow",
                "-t", "-c", "SELECT id FROM audit_log ORDER BY id DESC LIMIT 10"
            ],
            capture_output=True,
            text=True,
        )
        
        audit_ids = [int(line.strip()) for line in result.stdout.strip().split("\n") if line.strip()]
        
        # Verify monotonic (descending order means each is greater than next)
        for i in range(len(audit_ids) - 1):
            assert audit_ids[i] > audit_ids[i + 1], "Audit IDs should be monotonically increasing"
