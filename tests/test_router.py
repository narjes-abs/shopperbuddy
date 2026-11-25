"""The router: one node before the agent picks the goal (deal, discover) or asks (unclear).

Demo model: keyword rules. Any other model: a classification through the `Route` tool call.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel, tool_call
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.checkpoint.memory import InMemorySaver

from shopperbuddy.agent import build_graph
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import OTHER_REPLY, DemoChatModel, demo_route
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import make_tools

CATALOG = load_catalog()
QUESTION = ToolMessage(
    json.dumps({"type": "question", "product": {"id": "sony-wh1000xm5", "name": "Sony WH-1000XM5"}}),
    tool_call_id="c",
)


@pytest.mark.parametrize(
    ("text", "goal"),
    [
        ("Best price for Sony WH-1000XM5", "deal"),
        ("Headphones for flights under €300", "discover"),
        ("hello there", "unclear"),
        ("", "unclear"),
    ],
)
def test_demo_route_uses_keyword_rules(text: str, goal: str) -> None:
    assert demo_route([HumanMessage(text)], CATALOG) == goal


def test_demo_route_answer_to_a_question_card_stays_on_deal_search() -> None:
    messages = [HumanMessage("Best price for Sony"), QUESTION, AIMessage("ok"), HumanMessage("No discounts")]
    assert demo_route(messages, CATALOG) == "deal"


class RecordingModel(ScriptedChatModel):
    """Remembers the tool names bound for each call (the router binds `Route`)."""

    bound: list[list[str]] = []

    def bind_tools(self, tools: Any, **kwargs: Any) -> RecordingModel:
        names = [t.name if isinstance(t, BaseTool) else getattr(t, "__name__", str(t)) for t in tools]
        self.bound.append(names)
        return self


def run(
    tmp_path: Path, model: ScriptedChatModel | DemoChatModel, text: str
) -> list[BaseMessage]:
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(benefits_answered=True))
    tools = make_tools(CATALOG, store, lambda: date(2026, 11, 21))
    graph = build_graph(model, InMemorySaver(), "p", tools, route=True)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 14}
    state: dict[str, Any] = asyncio.run(graph.ainvoke({"messages": [("user", text)]}, config))
    messages: list[BaseMessage] = state["messages"]
    return messages


def route_call(goal: str) -> AIMessage:
    return tool_call("Route", {"goal": goal}, "route-1")


def test_unclear_request_goes_to_the_asking_path_with_no_tools(tmp_path: Path) -> None:
    model = RecordingModel(script=[route_call("unclear"), "What would you like to buy?"], bound=[])
    messages = run(tmp_path, model, "hmm")
    assert messages[-1].content == "What would you like to buy?"
    assert not [m for m in messages if isinstance(m, ToolMessage)]
    assert all("compute_total_cost" not in names for names in model.bound)


def test_deal_goal_gives_the_agent_only_the_deal_tools(tmp_path: Path) -> None:
    script: list[str | AIMessage] = [
        route_call("deal"),
        tool_call("compute_total_cost", {"product_id": "sony-wh1000xm5"}),
        "Done",
    ]
    model = RecordingModel(script=script, bound=[])
    messages = run(tmp_path, model, "price of the sony")
    assert json.loads(str(next(m for m in messages if isinstance(m, ToolMessage)).content))["type"] == "deal"
    assert sorted(model.bound[-1]) == sorted([
        "get_product",
        "get_cached_deal",
        "get_offers",
        "get_price_history",
        "get_deals",
        "get_shop_benefits",
        "get_trend",
        "compute_total_cost",
        "save_deal",
        "recall",
        "remember",
        "move_memory",
        "update_setting",
    ])


def test_discover_goal_gives_the_agent_only_the_search_products_tool(tmp_path: Path) -> None:
    model = RecordingModel(script=[route_call("discover"), "Here are some"], bound=[])
    run(tmp_path, model, "headphones for flights")
    assert sorted(model.bound[-1]) == ["move_memory", "recall", "remember", "search_products", "update_setting"]


@pytest.mark.parametrize(
    "reply",
    ["just text, no tool call", route_call("buy_everything"), tool_call("Route", {})],
)
def test_a_bad_classification_goes_to_the_asking_path(
    tmp_path: Path, reply: str | AIMessage
) -> None:
    model = RecordingModel(script=[reply, "Could you say more?"], bound=[])
    messages = run(tmp_path, model, "x")
    assert messages[-1].content == "Could you say more?"
    assert not [m for m in messages if isinstance(m, ToolMessage)]


def test_demo_model_routes_by_keywords_through_the_graph(tmp_path: Path) -> None:
    messages = run(tmp_path, DemoChatModel(catalog=CATALOG), "Best price for Sony WH-1000XM5")
    cards = [json.loads(str(m.content)) for m in messages if isinstance(m, ToolMessage)]
    assert "deal" in [c["type"] for c in cards]  # the save note comes in the same round


def test_demo_model_unclear_request_gets_the_demo_asking_reply(tmp_path: Path) -> None:
    messages = run(tmp_path, DemoChatModel(catalog=CATALOG), "hello there")
    assert messages[-1].content == OTHER_REPLY


# --- Review fixes (review-mvp-04b): fail closed, bounded classifier input, a warning ---


def test_an_unknown_goal_gets_no_tools_and_goes_to_clarify(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("shopperbuddy.agent.demo_route", lambda messages, catalog, about=None: "compare")
    messages = run(tmp_path, DemoChatModel(catalog=CATALOG), "Best price for Sony WH-1000XM5")
    assert not [m for m in messages if isinstance(m, ToolMessage)]  # no tool ran


class SeenModel(RecordingModel):
    """Also remembers the messages each model call received."""

    seen: list[list[BaseMessage]] = []

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Any:
        self.seen.append(list(messages))
        return super()._generate(messages, *args, **kwargs)


def _long_thread() -> list[BaseMessage]:
    old: list[BaseMessage] = []
    for i in range(15):
        old += [HumanMessage(f"old question {i}"), AIMessage(f"old answer {i}")]
    return old


def test_the_classifier_sees_only_the_last_shopper_message_on_a_long_thread(tmp_path: Path) -> None:
    model = SeenModel(script=[route_call("unclear"), "More?"], bound=[], seen=[])
    store = ProfileStore(tmp_path / "app.sqlite")
    graph = build_graph(model, InMemorySaver(), "p", make_tools(CATALOG, store, lambda: date(2026, 11, 21)), route=True)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 14}
    asyncio.run(graph.ainvoke({"messages": [*_long_thread(), HumanMessage("the new one")]}, config))
    classifier_input = model.seen[0]
    assert [m.content for m in classifier_input[1:]] == ["the new one"]
    assert isinstance(classifier_input[0], SystemMessage)


def test_the_classifier_is_told_when_the_shopper_answers_a_question_card(tmp_path: Path) -> None:
    model = SeenModel(script=[route_call("deal"), "ok"], bound=[], seen=[])
    store = ProfileStore(tmp_path / "app.sqlite")
    graph = build_graph(model, InMemorySaver(), "p", make_tools(CATALOG, store, lambda: date(2026, 11, 21)), route=True)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 14}
    thread = [
        HumanMessage("price of the sony"),
        AIMessage("", tool_calls=[{"name": "compute_total_cost", "args": {}, "id": "c1"}]),
        ToolMessage(json.dumps({"type": "question", "product": {"id": "x", "name": "X"}}), tool_call_id="c1"),
        AIMessage("One thing first"),
        HumanMessage("No discounts"),
    ]
    asyncio.run(graph.ainvoke({"messages": thread}, config))
    texts = [str(m.content) for m in model.seen[0]]
    assert any("benefits question" in t for t in texts)
    assert not any(isinstance(m, ToolMessage) for m in model.seen[0])  # never an orphan tool result


def test_a_reply_without_a_route_call_is_logged_as_a_warning(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    model = RecordingModel(script=["plain text, no call", "Could you say more?"], bound=[])
    with caplog.at_level(logging.WARNING, logger="shopperbuddy.agent"):
        run(tmp_path, model, "x")
    assert "Route" in caplog.text


def test_classifier_after_a_list_is_told_about_it() -> None:
    from shopperbuddy.agent import LIST_NOTE, classifier_input

    compare = ToolMessage(json.dumps({"type": "compare"}), tool_call_id="c")
    messages = [HumanMessage("headphones"), AIMessage("x"), compare, AIMessage("ok"), HumanMessage("drop battery")]
    sent = classifier_input(messages)
    assert [m.content for m in sent] == [LIST_NOTE, "drop battery"]


def settings_call(key: str, value: str, quote: str, call_id: str) -> dict[str, Any]:
    args = {"key": key, "op": "add", "value": value, "mode": "apply", "reason": "You said so.", "quote": quote}
    return {"name": "update_setting", "args": args, "id": call_id}


def test_a_profile_statement_alone_reaches_the_settings_tools(tmp_path: Path) -> None:
    """'I bank with Revolut and have PAYBACK' names no product: it is saved, not asked about."""
    text = "I bank with Revolut and have PAYBACK"
    bank = AIMessage(content="", tool_calls=[settings_call("bank_providers", "Revolut", "I bank with Revolut", "s1")])
    card = AIMessage(content="", tool_calls=[settings_call("memberships", "PAYBACK", "have PAYBACK", "s2")])
    model = RecordingModel(script=[route_call("profile"), bank, card, "Saved both."], bound=[])
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(benefits_answered=True))
    graph = build_graph(model, InMemorySaver(), "p", make_tools(CATALOG, store, lambda: date(2026, 11, 21)), route=True)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 14}
    state = asyncio.run(graph.ainvoke({"messages": [("user", text)]}, config))
    assert sorted(model.bound[-1]) == ["move_memory", "recall", "remember", "update_setting"]
    assert store.load().bank_providers == ("Revolut",)
    assert store.load().memberships == ("PAYBACK",)
    assert state["outcome"] == "clarify"  # no search ran


def test_a_profile_statement_in_a_deal_search_keeps_the_search(tmp_path: Path) -> None:
    script: list[str | AIMessage] = [
        route_call("deal"),
        tool_call("compute_total_cost", {"product_id": "sony-wh1000xm5"}),
        "Found it.",
        route_call("profile"),
        "Noted.",
        route_call("unclear"),
        "Still the cheapest.",
    ]
    model = RecordingModel(script=script, bound=[])
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(benefits_answered=True))
    graph = build_graph(model, InMemorySaver(), "p", make_tools(CATALOG, store, lambda: date(2026, 11, 21)), route=True)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 14}
    for text in ("price of the sony", "I have PAYBACK", "any cheaper?"):
        state = asyncio.run(graph.ainvoke({"messages": [("user", text)]}, config))
        assert state["goal"] == "deal", text
        assert "compute_total_cost" in model.bound[-1], text


def test_a_profile_goal_is_not_kept_by_a_follow_up(tmp_path: Path) -> None:
    script: list[str | AIMessage] = [route_call("profile"), "Noted.", route_call("unclear"), "What do you need?"]
    model = RecordingModel(script=script, bound=[])
    store = ProfileStore(tmp_path / "app.sqlite")
    graph = build_graph(model, InMemorySaver(), "p", make_tools(CATALOG, store, lambda: date(2026, 11, 21)), route=True)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 14}
    asyncio.run(graph.ainvoke({"messages": [("user", "I have PAYBACK")]}, config))
    state = asyncio.run(graph.ainvoke({"messages": [("user", "ok")]}, config))
    assert state["goal"] == "unclear"
    assert state["messages"][-1].content == "What do you need?"


def test_a_profile_turn_is_told_that_products_can_be_searched_next(tmp_path: Path) -> None:
    class Seeing(RecordingModel):
        seen: list[list[BaseMessage]] = []

        def _generate(self, messages: list[BaseMessage], *a: Any, **k: Any) -> Any:
            self.seen.append(list(messages))
            return super()._generate(messages, *a, **k)

    model = Seeing(script=[route_call("profile"), "Noted. What do you need?"], bound=[], seen=[])
    run(tmp_path, model, "I prefer over-ear headphones")
    assert any("never say you cannot search" in str(m.content) for m in model.seen[-1])
