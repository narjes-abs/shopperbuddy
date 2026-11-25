"""The tool-calling graph: scripted model calls tools, ToolMessages carry card JSON."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel, tool_call
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError

from shopperbuddy.agent import build_graph
from shopperbuddy.catalog import load_catalog
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import make_tools

FINAL: str | AIMessage = "Done for now"


def run(
    tmp_path: Path, script: Sequence[str | AIMessage], profile: Profile, limit: int = 10
) -> list[BaseMessage]:
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(profile)
    tools = make_tools(load_catalog(), store, lambda: date(2026, 11, 21))
    graph = build_graph(ScriptedChatModel(script=list(script)), InMemorySaver(), "Test prompt.", tools)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": limit}
    state: dict[str, Any] = asyncio.run(
        graph.ainvoke({"messages": [("user", "hello")]}, config)
    )
    messages: list[BaseMessage] = state["messages"]
    return messages


def tool_messages(messages: list[BaseMessage]) -> list[ToolMessage]:
    return [m for m in messages if isinstance(m, ToolMessage)]


def test_deal_search_returns_a_deal_card_then_the_final_text(tmp_path: Path) -> None:
    script = [tool_call("deal_search", {"product": "Sony WH-1000XM5"}), FINAL]
    messages = run(tmp_path, script, Profile(benefits_answered=True))
    (tool_message,) = tool_messages(messages)
    card = json.loads(str(tool_message.content))
    assert card["type"] == "deal"
    assert card["best"]["shop"] == "AudioHub"
    assert card["best"]["total_cost"] == "268.99"
    assert messages[-1].content == FINAL


def test_discover_returns_a_compare_card_with_four_items(tmp_path: Path) -> None:
    script = [tool_call("search_products", {"need": "Headphones for flights", "budget": "300"}), FINAL]
    messages = run(tmp_path, script, Profile(benefits_answered=True))
    (tool_message,) = tool_messages(messages)
    card = json.loads(str(tool_message.content))
    assert card["type"] == "compare"
    assert len(card["items"]) == 4


def test_unknown_product_returns_a_none_result(tmp_path: Path) -> None:
    script = [tool_call("deal_search", {"product": "Zorblax 9000"}), FINAL]
    messages = run(tmp_path, script, Profile(benefits_answered=True))
    (tool_message,) = tool_messages(messages)
    assert json.loads(str(tool_message.content)) == {
        "type": "none",
        "message": "Not in the catalog, and no price source lists it.",
    }


def test_unanswered_profile_gets_a_question_card(tmp_path: Path) -> None:
    script = [tool_call("deal_search", {"product": "Sony WH-1000XM5"}), FINAL]
    messages = run(tmp_path, script, Profile())
    (tool_message,) = tool_messages(messages)
    assert json.loads(str(tool_message.content))["type"] == "question"


def test_discover_without_a_budget_is_allowed(tmp_path: Path) -> None:
    script = [tool_call("search_products", {"need": "Headphones for flights"}), FINAL]
    messages = run(tmp_path, script, Profile(benefits_answered=True))
    (tool_message,) = tool_messages(messages)
    assert json.loads(str(tool_message.content))["type"] == "compare"


def test_recursion_limit_still_stops_a_tool_loop(tmp_path: Path) -> None:
    script: list[str | AIMessage] = [
        tool_call("deal_search", {"product": "Zorblax"}, f"c{i}") for i in range(20)
    ]
    with pytest.raises(GraphRecursionError):
        run(tmp_path, script, Profile(benefits_answered=True), limit=4)


def test_discover_with_unknown_metric_returns_the_available_ones(tmp_path: Path) -> None:
    script = [tool_call("search_products", {"need": "headphones", "metrics": ["colour"]}), FINAL]
    messages = run(tmp_path, script, Profile(benefits_answered=True))
    (tool_message,) = tool_messages(messages)
    assert json.loads(str(tool_message.content)) == {
        "type": "unknown_metric",
        "available": ["noise cancelling", "battery life", "comfort"],
    }


def test_get_trend_returns_the_stored_card_as_an_offer_and_none_when_unknown(tmp_path: Path) -> None:
    stored: dict[str, Any] = {
        "id": "live:a:1", "kind": "offer", "title": "T", "amount": "249.00", "amount_label": "offer_price",
        "currency": "EUR", "shop": "S", "found_on": "2026-11-21", "ends_on": None, "reasons": [],
        "source": {"id": "a", "name": "S", "url": None, "fetched_at": None}, "sample": False, "score": {"total": "1"},
    }
    store = ProfileStore(tmp_path / "app.sqlite")
    tools = make_tools(load_catalog(), store, lambda: date(2026, 11, 21), trend_card=lambda i: stored if i == "live:a:1" else None)
    tool = next(t for t in tools if t.name == "get_trend")
    offer = json.loads(tool.invoke({"id": "live:a:1"}))
    assert offer["type"] == "offer" and offer["amount"] == "249.00" and "score" not in offer
    assert json.loads(tool.invoke({"id": "live:a:2"}))["type"] == "none"


@pytest.mark.parametrize("budget", ["under €300", "300 EUR", "€300", "300", 300, "300.00"])
def test_a_budget_written_with_words_or_a_currency_still_flags_over_budget_items(
    tmp_path: Path, budget: Any
) -> None:
    """The Claude CLI passes budget "under €300": the card keeps 300 and flags the AirPods Max."""
    script = [tool_call("search_products", {"need": "headphones for flights", "budget": budget}), FINAL]
    (tool_message,) = tool_messages(run(tmp_path, script, Profile(benefits_answered=True)))
    card = json.loads(str(tool_message.content))
    assert card["budget"] == "300.00"
    over = {i["product"]["name"] for i in card["items"] if "Over budget" in i["chips"]}
    assert over == {"Apple AirPods Max"}


def test_a_budget_with_no_amount_is_sent_back_to_the_model(tmp_path: Path) -> None:
    script = [tool_call("search_products", {"need": "headphones for flights", "budget": "cheap"}), FINAL]
    (tool_message,) = tool_messages(run(tmp_path, script, Profile(benefits_answered=True)))
    assert json.loads(str(tool_message.content))["type"] == "tool_invalid"
