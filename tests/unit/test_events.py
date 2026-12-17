"""Unit tests for EventMapper."""

from __future__ import annotations

import pytest

from workflow.application.events import EventKind, EventMapper, MappedEvent


class TestEventMapper:
    """Tests for EventMapper.map() covering astream_events v2 kinds."""

    def test_map_chat_model_start(self) -> None:
        """on_chat_model_start maps correctly."""
        event = {
            "event": "on_chat_model_start",
            "name": "ChatAnthropic",
            "run_id": "run-123",
            "data": {"messages": []},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_CHAT_MODEL_START
        assert mapped.name == "ChatAnthropic"
        assert mapped.run_id == "run-123"
        assert mapped.token is None

    def test_map_chat_model_stream_with_string_content(self) -> None:
        """on_chat_model_stream extracts token from string content."""

        # Mock AIMessageChunk-like object
        class MockChunk:
            content = "Hello"

        event = {
            "event": "on_chat_model_stream",
            "name": "ChatAnthropic",
            "run_id": "run-123",
            "data": {"chunk": MockChunk()},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_CHAT_MODEL_STREAM
        assert mapped.token == "Hello"
        assert EventMapper.is_streamable(mapped) is True

    def test_map_chat_model_stream_with_list_content(self) -> None:
        """on_chat_model_stream extracts token from list content."""

        class MockChunk:
            content = [{"text": "World"}]

        event = {
            "event": "on_chat_model_stream",
            "name": "ChatAnthropic",
            "run_id": "run-123",
            "data": {"chunk": MockChunk()},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_CHAT_MODEL_STREAM
        assert mapped.token == "World"

    def test_map_chat_model_stream_with_string_list_content(self) -> None:
        """on_chat_model_stream handles list of strings."""

        class MockChunk:
            content = ["Token"]

        event = {
            "event": "on_chat_model_stream",
            "name": "ChatAnthropic",
            "run_id": "run-123",
            "data": {"chunk": MockChunk()},
        }
        mapped = EventMapper.map(event)

        assert mapped.token == "Token"

    def test_map_chat_model_end_with_usage(self) -> None:
        """on_chat_model_end extracts usage metadata."""

        class MockOutput:
            usage_metadata = {"input_tokens": 100, "output_tokens": 50}

        event = {
            "event": "on_chat_model_end",
            "name": "ChatAnthropic",
            "run_id": "run-123",
            "data": {"output": MockOutput()},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_CHAT_MODEL_END
        assert mapped.input_tokens == 100
        assert mapped.output_tokens == 50

    def test_map_chain_start(self) -> None:
        """on_chain_start maps correctly."""
        event = {
            "event": "on_chain_start",
            "name": "orchestrator",
            "run_id": "run-456",
            "data": {"input": {}},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_CHAIN_START
        assert mapped.name == "orchestrator"

    def test_map_chain_stream(self) -> None:
        """on_chain_stream maps correctly."""
        event = {
            "event": "on_chain_stream",
            "name": "orchestrator",
            "run_id": "run-456",
            "data": {"chunk": {}},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_CHAIN_STREAM

    def test_map_chain_end(self) -> None:
        """on_chain_end maps correctly."""
        event = {
            "event": "on_chain_end",
            "name": "orchestrator",
            "run_id": "run-456",
            "data": {"output": {}},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_CHAIN_END

    def test_map_tool_start(self) -> None:
        """on_tool_start maps correctly."""
        event = {
            "event": "on_tool_start",
            "name": "search",
            "run_id": "run-789",
            "data": {"input": {"query": "test"}},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_TOOL_START
        assert mapped.name == "search"

    def test_map_tool_end(self) -> None:
        """on_tool_end maps correctly."""
        event = {
            "event": "on_tool_end",
            "name": "search",
            "run_id": "run-789",
            "data": {"output": "results"},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_TOOL_END

    def test_map_unknown_event(self) -> None:
        """Unknown events map to UNKNOWN kind."""
        event = {
            "event": "on_something_new",
            "name": "unknown",
            "run_id": "run-000",
            "data": {},
        }
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.UNKNOWN

    def test_map_missing_fields(self) -> None:
        """Missing fields handled gracefully."""
        event = {"event": "on_chain_start"}
        mapped = EventMapper.map(event)

        assert mapped.kind == EventKind.ON_CHAIN_START
        assert mapped.name == ""
        assert mapped.run_id == ""
        assert mapped.data == {}

    def test_is_streamable_false_for_non_stream_events(self) -> None:
        """is_streamable returns False for non-stream events."""
        event = {
            "event": "on_chat_model_start",
            "name": "ChatAnthropic",
            "run_id": "run-123",
            "data": {},
        }
        mapped = EventMapper.map(event)

        assert EventMapper.is_streamable(mapped) is False

    def test_is_streamable_false_for_empty_token(self) -> None:
        """is_streamable returns False when token is None."""

        class MockChunk:
            content = None

        event = {
            "event": "on_chat_model_stream",
            "name": "ChatAnthropic",
            "run_id": "run-123",
            "data": {"chunk": MockChunk()},
        }
        mapped = EventMapper.map(event)

        assert EventMapper.is_streamable(mapped) is False
