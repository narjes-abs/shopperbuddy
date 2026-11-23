"""The agent graph: a router, then a goal-based tool agent, with a checkpointer.

With `route=True` (the API) a request flows like this:

    START -> router -> assistant <-> tools -> END     goal "deal" or "discover": the assistant
                   \\-> clarify -> END                  sees only that goal's tools
                                                      goal "unclear": ask, no tools

The router is one node. The Demo model's "classification" is its keyword rules; any other model classifies
the request with a `Route` tool call, and a missing or invalid answer counts as "unclear".
With `route=False` there is one assistant with every tool (no router).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from pydantic import BaseModel, ValidationError

from shopperbuddy.chat_models import DemoChatModel, Goal, demo_route
from shopperbuddy.tools import GOAL_TOOLS

logger = logging.getLogger(__name__)

ROUTE_INSTRUCTION = (
    "Pick the goal of the shopper's last message by calling the Route tool: 'deal' to find "
    "where to buy one named product, 'discover' to suggest products for a need, 'unclear' "
    "when it is neither."
)
CLARIFY_PROMPT = (
    "You are ShopperBuddy, a friendly shopping assistant. The shopper's request is not clear "
    "yet. Ask one short question: which product, or what need. Do not invent products or prices."
)
QUESTION_NOTE = (
    "The assistant just asked the shopper the shop benefits question; a short answer to it "
    "continues the same deal search."
)
LIST_NOTE = (
    "The assistant just showed the shopper a list of products. Adding or dropping a metric of "
    "that list is 'discover'; choosing one of its products is 'deal'."
)


class Route(BaseModel):
    """The router's answer."""

    goal: Goal


class AgentState(MessagesState):
    goal: str


def classifier_input(messages: Sequence[BaseMessage]) -> list[BaseMessage]:
    """What the router reads: the last shopper message, plus a note when it answers a question
    card. Trimmed on purpose (the stored thread is untouched), so routing costs the same on
    turn 1 and turn 50. No tool result is passed on alone: providers reject orphan ones."""
    last_human = next(m for m in reversed(messages) if isinstance(m, HumanMessage))
    latest_tool = next((m for m in reversed(messages) if isinstance(m, ToolMessage)), None)
    answers_question = False
    answers_list = False
    if latest_tool is not None and messages.index(latest_tool) > messages.index(last_human) - 3:
        try:
            kind = json.loads(str(latest_tool.content)).get("type")
            answers_question = kind == "question"
            answers_list = kind in {"compare", "unknown_metric"}
        except (ValueError, AttributeError):
            pass
    note = [SystemMessage(QUESTION_NOTE)] if answers_question else []
    note += [SystemMessage(LIST_NOTE)] if answers_list else []
    return [*note, last_human]


async def classify(model: BaseChatModel, messages: Sequence[BaseMessage]) -> Goal:
    """Ask the model for a goal through the `Route` tool; anything unusable is 'unclear'."""
    asker = model.bind_tools([Route], tool_choice="Route")
    reply = await asker.ainvoke([SystemMessage(ROUTE_INSTRUCTION), *classifier_input(messages)])
    for call in getattr(reply, "tool_calls", None) or []:
        if call["name"] == "Route":
            try:
                return Route.model_validate(call["args"]).goal
            except ValidationError:
                break
    logger.warning("router: the model gave no valid Route call; asking the shopper instead")
    return "unclear"


def build_graph(
    model: BaseChatModel,
    checkpointer: BaseCheckpointSaver[Any],
    system_prompt: str,
    tools: Sequence[BaseTool],
    route: bool = False,
    memory_note: Callable[[], str] | None = None,
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Compile the graph described in the module docstring. The system prompt is prepended
    at call time, followed by `memory_note()` (long-term memory) when that is not empty.

    A run may pass `configurable.model`; every node then uses it instead of `model`,
    so one turn never mixes two models.
    """

    def turn_model(config: RunnableConfig) -> BaseChatModel:
        chosen: BaseChatModel | None = config.get("configurable", {}).get("model")
        return chosen if chosen is not None else model

    async def router(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        chosen = turn_model(config)
        messages = state["messages"]
        if isinstance(chosen, DemoChatModel):
            return {"goal": demo_route(messages, chosen.catalog)}
        return {"goal": await classify(chosen, messages)}

    async def assistant(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        # Fail closed: in route mode an unknown goal gets no tools (the edge below never sends one).
        allowed = GOAL_TOOLS.get(state.get("goal", ""), ()) if route else None
        usable = [t for t in tools if allowed is None or t.name in allowed]
        note = memory_note() if memory_note else ""
        prompt = f"{system_prompt}\n\n{note}" if note else system_prompt
        reply = await turn_model(config).bind_tools(usable).ainvoke(
            [SystemMessage(prompt), *state["messages"]]
        )
        return {"messages": [reply]}

    async def clarify(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        reply = await turn_model(config).ainvoke(
            [SystemMessage(CLARIFY_PROMPT), *state["messages"]]
        )
        return {"messages": [reply]}

    builder = StateGraph(AgentState)
    builder.add_node("assistant", assistant)
    builder.add_node("tools", ToolNode(tools))
    builder.add_conditional_edges("assistant", tools_condition, {"tools": "tools", END: END})
    builder.add_edge("tools", "assistant")
    if route:
        builder.add_node("router", router)
        builder.add_node("clarify", clarify)
        builder.add_edge(START, "router")
        builder.add_conditional_edges(
            "router",
            lambda state: state["goal"] if state["goal"] in GOAL_TOOLS else "clarify",
            {"deal": "assistant", "discover": "assistant", "clarify": "clarify"},
        )
        builder.add_edge("clarify", END)
    else:
        builder.add_edge(START, "assistant")
    return builder.compile(checkpointer=checkpointer)
