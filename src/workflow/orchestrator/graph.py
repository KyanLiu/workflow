"""LangGraph orchestrator with per-turn execution."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any, Annotated, TypedDict, cast

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import StateGraph, END
from langgraph.graph.message import add_messages

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel
    from langgraph.checkpoint.base import BaseCheckpointSaver

from workflow.domain.models import Message, Role


class OrchestratorState(TypedDict):
    """State for the orchestrator graph."""

    messages: Annotated[list[BaseMessage], add_messages]
    current_specialist: str | None


class OrchestratorGraph:
    """
    Per-turn LangGraph orchestrator with specialist routing.

    For the foundation piece, includes one trivial 'general' fallback specialist.
    Future pieces will add data-driven specialist selection.
    """

    def __init__(
        self,
        model: BaseChatModel,
        checkpointer: BaseCheckpointSaver[Any] | None = None,
    ) -> None:
        self._model = model
        self._checkpointer = checkpointer
        self._graph: Any = self._build_graph()
        model_name = getattr(model, "model_name", None) or getattr(model, "model", None)
        self._model_name: str = str(model_name) if model_name else "unknown"

    @property
    def model_name(self) -> str:
        """Get the model name for cost calculation."""
        return self._model_name

    def _build_graph(self) -> Any:
        """Build the LangGraph state graph."""
        graph: StateGraph[OrchestratorState] = StateGraph(OrchestratorState)

        # Add nodes
        graph.add_node("router", self._router_node)
        graph.add_node("general", self._general_specialist_node)

        # Set entry point
        graph.set_entry_point("router")

        # Add edges
        graph.add_conditional_edges(
            "router",
            self._route_to_specialist,
            {
                "general": "general",
                "end": END,
            },
        )
        graph.add_edge("general", END)

        # Compile with checkpointer if available
        if self._checkpointer:
            return graph.compile(checkpointer=self._checkpointer)
        return graph.compile()

    async def _router_node(self, state: OrchestratorState) -> dict[str, Any]:
        """
        Router node - decides which specialist to invoke.

        For now, always routes to 'general'. Future pieces will
        use an LLM or rules to select specialists.
        """
        return {"current_specialist": "general"}

    def _route_to_specialist(self, state: OrchestratorState) -> str:
        """Route to the selected specialist or end."""
        specialist = state.get("current_specialist")
        if specialist:
            return specialist
        return "end"

    async def _general_specialist_node(self, state: OrchestratorState) -> dict[str, Any]:
        """
        General fallback specialist - handles all messages.

        This is a trivial implementation that just passes messages
        to the model. Future pieces will add specialized behavior.
        """
        messages = state.get("messages", [])

        # Add system message for the general specialist
        system_msg = SystemMessage(
            content="You are a helpful assistant. Answer questions clearly and concisely."
        )

        # Invoke model
        response = await self._model.ainvoke([system_msg] + messages)

        return {"messages": [response]}

    def _convert_message(self, msg: Message) -> BaseMessage:
        """Convert domain Message to LangChain BaseMessage."""
        if msg.role == Role.USER:
            return HumanMessage(content=msg.content)
        elif msg.role == Role.ASSISTANT:
            return AIMessage(content=msg.content)
        elif msg.role == Role.SYSTEM:
            return SystemMessage(content=msg.content)
        else:
            # Tool messages etc. - treat as human for now
            return HumanMessage(content=msg.content)

    async def stream(
        self,
        thread_id: str,
        message: Message,
    ) -> AsyncIterator[dict[str, Any]]:
        """
        Stream events from the orchestrator for a single turn.

        Uses astream_events v2 for fine-grained event streaming.
        """
        config = {
            "configurable": {"thread_id": thread_id},
        }

        input_state: OrchestratorState = {
            "messages": [self._convert_message(message)],
            "current_specialist": None,
        }

        async for event in self._graph.astream_events(
            input_state,
            config=config,
            version="v2",
        ):
            yield event

    async def invoke(
        self,
        thread_id: str,
        message: Message,
    ) -> str:
        """
        Invoke the orchestrator and return the final response.

        Non-streaming version for simpler use cases.
        """
        config = {
            "configurable": {"thread_id": thread_id},
        }

        input_state: OrchestratorState = {
            "messages": [self._convert_message(message)],
            "current_specialist": None,
        }

        result = await self._graph.ainvoke(input_state, config=config)
        messages = result.get("messages", [])

        if messages:
            last = messages[-1]
            if isinstance(last, AIMessage):
                return str(last.content)

        return ""
