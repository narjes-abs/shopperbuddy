"""The agent graph: one assistant node over message state, with a checkpointer."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition


def build_graph(
    model: BaseChatModel,
    checkpointer: BaseCheckpointSaver[Any],
    system_prompt: str,
    tools: Sequence[BaseTool],
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Compile assistant -> tools -> assistant. The system prompt is prepended at call time."""
    bound = model.bind_tools(tools)

    async def assistant(state: MessagesState) -> dict[str, Any]:
        reply = await bound.ainvoke([SystemMessage(system_prompt), *state["messages"]])
        return {"messages": [reply]}

    builder = StateGraph(MessagesState)
    builder.add_node("assistant", assistant)
    builder.add_node("tools", ToolNode(tools))
    builder.add_edge(START, "assistant")
    builder.add_conditional_edges("assistant", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "assistant")
    return builder.compile(checkpointer=checkpointer)
