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

from shopperbuddy.agent import build_graph, is_advice, turn_messages
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import STEP_TYPES, make_tools


def run_state(tmp_path: Path, profile: Profile, *texts: str, route: bool = True) -> dict[str, Any]:
    catalog = load_catalog()
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(profile)
    tools = make_tools(catalog, store, lambda: date(2026, 11, 21))
    graph = build_graph(DemoChatModel(catalog=catalog), InMemorySaver(), "Test prompt.", tools, route=route)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 12}

    async def go() -> dict[str, Any]:
        state: dict[str, Any] = {}
        for text in texts:
            state = await graph.ainvoke({"messages": [("user", text)]}, config)
        return state

    return asyncio.run(go())


def run(tmp_path: Path, profile: Profile, *texts: str) -> list[BaseMessage]:
    messages: list[BaseMessage] = run_state(tmp_path, profile, *texts, route=False)["messages"]
    return messages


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


def test_unknown_product_is_not_in_the_sample_catalog_and_the_outcome_is_none(tmp_path: Path) -> None:
    for text in ("Best price for a Pixel 9", "Best price for a Zorblax 9000", "how much is the cheapest Pixel 9?"):
        state = run_state(tmp_path, Profile(benefits_answered=True), text)
        (card,) = cards(state["messages"])
        assert card["type"] == "none"
        assert "not in the sample catalog" in str(state["messages"][-2].content)
        assert is_advice(state["messages"][-1])  # general advice follows, never a card
        assert state["outcome"] == "none"


def test_a_price_ask_with_no_product_named_still_gets_the_generic_demo_text(tmp_path: Path) -> None:
    for text in ("what is the best price?", "best price for it"):
        messages = run(tmp_path, Profile(benefits_answered=True), text)
        assert cards(messages) == []
        assert str(messages[-1].content).startswith("I am the Demo model and know only")


def test_a_follow_up_after_a_deal_answers_about_the_same_product(tmp_path: Path) -> None:
    for follow_up in ("any cheaper?", "and the runner-up?"):
        state = run_state(
            tmp_path, Profile(benefits_answered=True), "Best price for Sony WH-1000XM5", follow_up
        )
        deal = cards(turn_messages(state["messages"]))[-1]
        assert deal["type"] == "deal"
        assert deal["product"]["name"] == "Sony WH-1000XM5"
        assert state["outcome"] == "found"


def test_a_follow_up_after_a_not_found_stays_generic(tmp_path: Path) -> None:
    messages = run(tmp_path, Profile(benefits_answered=True), "Best price for a Pixel 9", "any cheaper?")
    assert [c["type"] for c in cards(turn_messages(messages))] == []
    assert str(messages[-1].content).startswith("I am the Demo model and know only")
