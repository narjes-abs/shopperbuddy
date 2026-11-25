"""Deal search as three tools (get_product, get_offers, compute_total_cost), end to end.

Seams: the tool graph with the scripted model, and the Demo model through the HTTP API.
Totals are worked out by hand from `sample_catalog.json` (Sony at AudioHub: 279.00 + 4.99
shipping - 15.00 BLACKWEEK coupon = 268.99).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

from conftest import ScriptedChatModel, tool_call
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver

from shopperbuddy.agent import build_graph
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import make_tools

SONY = "sony-wh1000xm5"


def run_scripted(tmp_path: Path, script: Sequence[str | AIMessage]) -> list[ToolMessage]:
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(benefits_answered=True))
    tools = make_tools(load_catalog(), store, lambda: date(2026, 11, 21))
    graph = build_graph(ScriptedChatModel(script=list(script)), InMemorySaver(), "p", tools)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 12}
    state: dict[str, Any] = asyncio.run(graph.ainvoke({"messages": [("user", "hi")]}, config))
    messages: list[BaseMessage] = state["messages"]
    return [m for m in messages if isinstance(m, ToolMessage)]


def payloads(messages: list[ToolMessage]) -> list[dict[str, Any]]:
    return [json.loads(str(m.content)) for m in messages]


def test_get_product_finds_the_product_by_name(tmp_path: Path) -> None:
    (result,) = payloads(run_scripted(tmp_path, [tool_call("get_product", {"query": "xm5"}), "ok"]))
    assert result["type"] == "product"
    assert result["product"]["id"] == SONY


def test_get_product_unknown_is_the_honest_none_result(tmp_path: Path) -> None:
    (result,) = payloads(
        run_scripted(tmp_path, [tool_call("get_product", {"query": "Zorblax 9000"}), "ok"])
    )
    assert result == {"type": "none", "message": "Not in the catalog, and no price source lists it."}


def test_get_offers_lists_every_shop_with_price_shipping_and_date(tmp_path: Path) -> None:
    (result,) = payloads(
        run_scripted(tmp_path, [tool_call("get_offers", {"product_id": SONY}), "ok"])
    )
    assert result["type"] == "offers"
    by_shop = {o["shop"]: o for o in result["offers"]}
    assert set(by_shop) == {"SoundShop", "AudioHub", "TechMarkt", "CityElectro"}
    assert by_shop["AudioHub"] == {
        "shop": "AudioHub",
        "price": "279.00",
        "shipping": "4.99",
        "found_on": "2026-11-20",
        "source": "sample",
    }


def test_get_offers_unknown_product_id_is_the_none_result(tmp_path: Path) -> None:
    (result,) = payloads(
        run_scripted(tmp_path, [tool_call("get_offers", {"product_id": "nope"}), "ok"])
    )
    assert result["type"] == "none"


def test_compute_total_cost_returns_the_deal_card_from_the_pricing_module(tmp_path: Path) -> None:
    (result,) = payloads(
        run_scripted(tmp_path, [tool_call("compute_total_cost", {"product_id": SONY}), "ok"])
    )
    assert result["type"] == "deal"
    assert result["best"]["shop"] == "AudioHub"
    assert result["best"]["total_cost"] == "268.99"
    assert result["best"]["found_on"] == "2026-11-20"


def test_compute_total_cost_unknown_product_id_is_the_none_result(tmp_path: Path) -> None:
    (result,) = payloads(
        run_scripted(tmp_path, [tool_call("compute_total_cost", {"product_id": "nope"}), "ok"])
    )
    assert result == {"type": "none", "message": "Not in the catalog, and no price source lists it."}


def test_get_deals_lists_the_deals_at_shops_that_sell_the_product(tmp_path: Path) -> None:
    (result,) = payloads(run_scripted(tmp_path, [tool_call("get_deals", {"product_id": SONY}), "ok"]))
    assert result["type"] == "deals"
    assert result["deals"] == [
        {
            "id": "audiohub-blackweek",
            "name": "BLACKWEEK",
            "kind": "coupon",
            "shop": "AudioHub",
            "amount": "15.00",
        },
        {
            "id": "audiohub-welcome",
            "name": "WELCOME",
            "kind": "coupon",
            "shop": "AudioHub",
            "amount": "10.00",
        },
    ]


def test_get_deals_for_a_product_nobody_sells_is_the_none_result(tmp_path: Path) -> None:
    (result,) = payloads(run_scripted(tmp_path, [tool_call("get_deals", {"product_id": "nope"}), "ok"]))
    assert result["type"] == "none"


def test_get_shop_benefits_lists_account_benefits_at_those_shops(tmp_path: Path) -> None:
    script: list[str | AIMessage] = [tool_call("get_shop_benefits", {"product_id": SONY}), "ok"]
    (result,) = payloads(run_scripted(tmp_path, script))
    assert result["type"] == "benefits"
    assert [b["id"] for b in result["benefits"]] == ["soundshop-student"]
    assert result["benefits"][0]["amount"] == "40.00"


def run_demo(tmp_path: Path, *texts: str) -> list[BaseMessage]:
    catalog = load_catalog()
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(benefits_answered=True))
    tools = make_tools(catalog, store, lambda: date(2026, 11, 21))
    graph = build_graph(DemoChatModel(catalog=catalog), InMemorySaver(), "p", tools)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 12}

    async def go() -> list[BaseMessage]:
        state: dict[str, Any] = {}
        for text in texts:
            state = await graph.ainvoke({"messages": [("user", text)]}, config)
        messages: list[BaseMessage] = state["messages"]
        return messages

    return asyncio.run(go())


def rounds_of(messages: list[BaseMessage]) -> list[list[str]]:
    return [[c["name"] for c in m.tool_calls] for m in messages if isinstance(m, AIMessage) and m.tool_calls]


def test_demo_model_asks_the_cache_then_looks_up_together_then_computes_and_saves(
    tmp_path: Path,
) -> None:
    messages = run_demo(tmp_path, "Best price for Sony WH-1000XM5")
    assert rounds_of(messages) == [
        ["get_product"],
        ["get_cached_deal"],
        ["get_offers", "get_deals", "get_shop_benefits"],
        ["compute_total_cost", "save_deal"],
    ]
    ids = [c["id"] for m in messages if isinstance(m, AIMessage) for c in m.tool_calls]
    assert len(ids) == len(set(ids)) == 7  # parallel calls need their own ids
    cards = [p for p in payloads([m for m in messages if isinstance(m, ToolMessage)]) if p["type"] == "deal"]
    assert [c["best"]["total_cost"] for c in cards] == ["268.99"]
    assert messages[-1].content == "Here is the lowest total cost I found in the sample catalog."


def test_demo_model_serves_a_repeat_question_from_the_cache(tmp_path: Path) -> None:
    messages = run_demo(tmp_path, "Best price for Sony WH-1000XM5", "Best price for Sony WH-1000XM5")
    second = rounds_of(messages)[4:]
    assert second == [["get_product"], ["get_cached_deal"]]
    last = payloads([m for m in messages if isinstance(m, ToolMessage)])[-1]
    assert last["type"] == "deal" and last["cached"] is True
    assert messages[-1].content == "Here is the lowest total cost I found in the sample catalog."


def test_demo_model_answer_after_the_question_card_computes_the_total(tmp_path: Path) -> None:
    catalog = load_catalog()
    store = ProfileStore(tmp_path / "app.sqlite")  # benefits not answered: a question card first
    tools = make_tools(catalog, store, lambda: date(2026, 11, 21))
    graph = build_graph(DemoChatModel(catalog=catalog), InMemorySaver(), "p", tools)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 12}

    async def go() -> list[BaseMessage]:
        await graph.ainvoke({"messages": [("user", "Best price for Sony WH-1000XM5")]}, config)
        store.save(Profile(benefits_answered=True))
        state: dict[str, Any] = await graph.ainvoke({"messages": [("user", "No discounts")]}, config)
        messages: list[BaseMessage] = state["messages"]
        return messages

    messages = asyncio.run(go())
    types = [p["type"] for p in payloads([m for m in messages if isinstance(m, ToolMessage)])]
    assert "deal" in types[-2:]  # the deal card, and the note that it was saved
