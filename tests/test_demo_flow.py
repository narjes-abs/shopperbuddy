"""The graph with the Demo model: routing end to end, no network."""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver

from shopperbuddy.agent import build_graph
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import STEP_TYPES, make_tools


def run(tmp_path: Path, profile: Profile, *texts: str) -> list[BaseMessage]:
    catalog = load_catalog()
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(profile)
    tools = make_tools(catalog, store, lambda: date(2026, 11, 21))
    graph = build_graph(DemoChatModel(catalog=catalog), InMemorySaver(), "Test prompt.", tools)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 12}

    async def go() -> list[BaseMessage]:
        state: dict[str, Any] = {}
        for text in texts:
            state = await graph.ainvoke({"messages": [("user", text)]}, config)
        messages: list[BaseMessage] = state["messages"]
        return messages

    return asyncio.run(go())


def cards(messages: list[BaseMessage]) -> list[dict[str, Any]]:
    parsed = [json.loads(str(m.content)) for m in messages if isinstance(m, ToolMessage)]
    return [c for c in parsed if c["type"] not in STEP_TYPES]  # steps, not cards


def test_fresh_profile_gets_question_card_then_one_thing_first(tmp_path: Path) -> None:
    messages = run(tmp_path, Profile(), "Best price for Sony WH-1000XM5")
    assert [c["type"] for c in cards(messages)] == ["question"]
    assert isinstance(messages[-1], AIMessage)
    assert messages[-1].content == "One thing first, so the total is right."


def test_answered_profile_gets_deal_card_from_audiohub(tmp_path: Path) -> None:
    messages = run(
        tmp_path,
        Profile(benefits_answered=True),
        "Best price for Sony WH-1000XM5",
        "No discounts",
    )
    (deal,) = cards(messages)
    assert deal["type"] == "deal"
    assert deal["best"]["shop"] == "AudioHub"
    assert deal["best"]["total_cost"] == "268.99"


def test_flight_headphones_give_compare_card_with_four_items(tmp_path: Path) -> None:
    messages = run(tmp_path, Profile(benefits_answered=True), "Headphones for flights under €300")
    (compare,) = cards(messages)
    assert compare["type"] == "compare"
    assert len(compare["items"]) == 4


def test_unknown_product_gets_demo_text_without_tool_message(tmp_path: Path) -> None:
    messages = run(tmp_path, Profile(benefits_answered=True), "Best price for a Zorblax 9000")
    assert cards(messages) == []
    assert str(messages[-1].content).startswith("I am the Demo model and know only")
