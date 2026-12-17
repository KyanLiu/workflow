"""Event mapping for LangGraph astream_events v2."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class EventKind(str, Enum):
    """Kinds of events from astream_events v2."""

    # Chat model events
    ON_CHAT_MODEL_START = "on_chat_model_start"
    ON_CHAT_MODEL_STREAM = "on_chat_model_stream"
    ON_CHAT_MODEL_END = "on_chat_model_end"

    # Chain events
    ON_CHAIN_START = "on_chain_start"
    ON_CHAIN_STREAM = "on_chain_stream"
    ON_CHAIN_END = "on_chain_end"

    # Tool events
    ON_TOOL_START = "on_tool_start"
    ON_TOOL_END = "on_tool_end"

    # Other
    UNKNOWN = "unknown"


@dataclass
class MappedEvent:
    """A normalized event from the LangGraph stream."""

    kind: EventKind
    name: str
    run_id: str
    data: dict[str, Any]
    # Token content for streaming
    token: str | None = None
    # Usage info (populated on model end)
    input_tokens: int | None = None
    output_tokens: int | None = None


class EventMapper:
    """
    Maps LangGraph astream_events v2 to normalized MappedEvent.

    astream_events v2 format:
    {
        "event": "on_chat_model_stream",
        "name": "ChatAnthropic",
        "run_id": "...",
        "data": {...},
        ...
    }
    """

    @staticmethod
    def map(event: dict[str, Any]) -> MappedEvent:
        """Map a raw LangGraph event to a MappedEvent."""
        event_type = event.get("event", "")
        name = event.get("name", "")
        run_id = event.get("run_id", "")
        data = event.get("data", {})

        try:
            kind = EventKind(event_type)
        except ValueError:
            kind = EventKind.UNKNOWN

        mapped = MappedEvent(
            kind=kind,
            name=name,
            run_id=run_id,
            data=data,
        )

        # Extract token for streaming events
        if kind == EventKind.ON_CHAT_MODEL_STREAM:
            chunk = data.get("chunk")
            if chunk is not None:
                # AIMessageChunk content
                content = getattr(chunk, "content", None)
                if isinstance(content, str):
                    mapped.token = content
                elif isinstance(content, list) and content:
                    # Could be a list of content blocks
                    first = content[0]
                    if isinstance(first, dict):
                        mapped.token = first.get("text", "")
                    elif isinstance(first, str):
                        mapped.token = first

        # Extract usage for model end events
        if kind == EventKind.ON_CHAT_MODEL_END:
            output = data.get("output")
            if output is not None:
                usage_metadata = getattr(output, "usage_metadata", None)
                if usage_metadata:
                    mapped.input_tokens = usage_metadata.get("input_tokens")
                    mapped.output_tokens = usage_metadata.get("output_tokens")

        return mapped

    @staticmethod
    def is_streamable(event: MappedEvent) -> bool:
        """Check if this event should produce SSE output."""
        return event.kind == EventKind.ON_CHAT_MODEL_STREAM and event.token is not None
