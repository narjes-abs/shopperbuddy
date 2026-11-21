"""The agent graph: one assistant node over message state, with a checkpointer."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph


def build_graph(
    model: BaseChatModel, checkpointer: BaseCheckpointSaver[Any], system_prompt: str
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Compile the graph. The system prompt is prepended at call time, not stored."""

    async def assistant(state: MessagesState) -> dict[str, Any]:
        reply = await model.ainvoke([SystemMessage(system_prompt), *state["messages"]])
        return {"messages": [reply]}

    builder = StateGraph(MessagesState)
    builder.add_node("assistant", assistant)
    builder.add_edge(START, "assistant")
    builder.add_edge("assistant", END)
    return builder.compile(checkpointer=checkpointer)
