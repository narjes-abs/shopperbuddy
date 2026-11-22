"""Cached deals, price history and stale prices (MVP 06).

Seams: `DealCache` and `stale_warning` directly, the tools through the graph with the scripted
model, and the HTTP API with the scripted model and an injected clock (`now_fn`, `today_fn`).
Expected values are worked out by hand from `sample_catalog.json`: the Sony WH-1000XM5 best
way with no discounts is AudioHub, 279.00 + 4.99 shipping - 15.00 BLACKWEEK = 268.99, price
found on 2026-11-20 (SoundShop and TechMarkt were found on 2026-11-21).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel, tool_call
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from test_api import make_settings, parse_sse, route_to

from shopperbuddy.agent import build_graph
from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.deal_cache import DealCache, PricePoint, deal_key, stale_warning
from shopperbuddy.pricing import Offer
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import make_tools

SONY = "sony-wh1000xm5"
SAVED_AT = datetime(2026, 11, 22, 10, 0, 0, tzinfo=UTC)
DAY = date(2026, 11, 21)


# --- stale_warning: a price is stale when older than the setting (the limit itself is fresh) ---


@pytest.mark.parametrize(
    ("age_days", "stale"),
    [(0, False), (2, False), (3, False), (4, True), (30, True), (-1, False)],
)
def test_price_is_stale_only_past_the_limit(age_days: int, stale: bool) -> None:
    found = date(2026, 11, 20)
    warning = stale_warning("AudioHub", found, found + timedelta(days=age_days), 3)
    assert (warning is not None) is stale


def test_limit_of_zero_days_flags_any_older_price() -> None:
    assert stale_warning("AudioHub", DAY, DAY, 0) is None
    assert stale_warning("AudioHub", DAY, DAY + timedelta(days=1), 0) is not None


def test_warning_names_the_shop_the_age_and_the_date() -> None:
    warning = stale_warning("AudioHub", date(2026, 11, 20), date(2026, 11, 27), 3)
    assert warning is not None
    assert "AudioHub" in warning and "7 days old" in warning and "2026-11-20" in warning
    assert "best price" in warning  # only the best price is checked, so the text says so


# --- DealCache: window edges, key, history ---


def card(total: str = "268.99") -> dict[str, Any]:
    return {"type": "deal", "best": {"shop": "AudioHub", "total_cost": total}}


@pytest.mark.parametrize(
    ("hours", "age", "hit"),
    [
        (24, timedelta(0), True),
        (24, timedelta(hours=24) - timedelta(seconds=1), True),
        (24, timedelta(hours=24), True),
        (24, timedelta(hours=24, seconds=1), False),
        (0, timedelta(0), False),
        (0, timedelta(seconds=1), False),
    ],
)
def test_cached_deal_is_reused_up_to_the_window_inclusive(
    tmp_path: Path, hours: int, age: timedelta, hit: bool
) -> None:
    cache = DealCache(tmp_path / "app.sqlite")
    cache.save_deal("k", card(), SAVED_AT)
    found = cache.cached_deal("k", SAVED_AT + age, hours)
    assert (found is not None) is hit
    if found is not None:
        assert found.card == card()
        assert found.saved_at == SAVED_AT


def test_empty_cache_and_other_key_give_nothing(tmp_path: Path) -> None:
    cache = DealCache(tmp_path / "app.sqlite")
    assert cache.cached_deal("k", SAVED_AT, 24) is None
    cache.save_deal("k", card(), SAVED_AT)
    assert cache.cached_deal("other", SAVED_AT, 24) is None


def test_saving_again_replaces_the_cached_deal(tmp_path: Path) -> None:
    cache = DealCache(tmp_path / "app.sqlite")
    cache.save_deal("k", card("268.99"), SAVED_AT)
    cache.save_deal("k", card("259.00"), SAVED_AT + timedelta(hours=1))
    found = cache.cached_deal("k", SAVED_AT + timedelta(hours=1), 24)
    assert found is not None and found.card == card("259.00")


def test_key_depends_on_product_and_held_benefits_not_their_order() -> None:
    assert deal_key(SONY, ["b", "a"]) == deal_key(SONY, ("a", "b"))
    assert deal_key(SONY, []) != deal_key(SONY, ["a"])
    assert deal_key(SONY, ["a"]) != deal_key("bose-qc-ultra", ["a"])


def test_price_history_is_kept_sorted_and_not_duplicated(tmp_path: Path) -> None:
    cache = DealCache(tmp_path / "app.sqlite")
    older = Offer(SONY, "AudioHub", Decimal("289.00"), Decimal("4.99"), date(2026, 11, 10))
    today = Offer(SONY, "AudioHub", Decimal("279.00"), Decimal("4.99"), date(2026, 11, 20))
    cache.record_prices([today, older])
    cache.record_prices([today])
    assert cache.price_history(SONY) == [
        PricePoint("AudioHub", Decimal("289.00"), date(2026, 11, 10)),
        PricePoint("AudioHub", Decimal("279.00"), date(2026, 11, 20)),
    ]
    assert cache.price_history("nothing") == []


# --- the tools through the graph ---


def run_tools(
    tmp_path: Path,
    script: Sequence[str | AIMessage],
    held: tuple[str, ...] = (),
    now: datetime = SAVED_AT,
    today: date = DAY,
    fresh_hours: int = 24,
    stale_after_days: int = 3,
) -> list[dict[str, Any]]:
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(held_benefit_ids=held, benefits_answered=True))
    tools = make_tools(
        load_catalog(),
        store,
        lambda: today,
        deal_cache=DealCache(tmp_path / "app.sqlite"),
        now_fn=lambda: now,
        fresh_hours=fresh_hours,
        stale_after_days=stale_after_days,
    )
    graph = build_graph(ScriptedChatModel(script=list(script)), InMemorySaver(), "p", tools)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 20}
    state = asyncio.run(graph.ainvoke({"messages": [("user", "hi")]}, config))
    return [json.loads(str(m.content)) for m in state["messages"] if isinstance(m, ToolMessage)]


def call(name: str, n: int = 1) -> AIMessage:
    return tool_call(name, {"product_id": SONY}, f"call-{name}-{n}")


def test_save_deal_then_price_history_lists_the_four_offers(tmp_path: Path) -> None:
    results = run_tools(
        tmp_path, [call("save_deal"), call("get_price_history"), "ok"], held=()
    )
    assert results[0] == {"type": "saved", "saved": True, "product_id": SONY}
    assert results[1] == {
        "type": "price_history",
        "product_id": SONY,
        "points": [
            {"shop": "CityElectro", "price": "309.00", "found_on": "2026-11-19"},
            {"shop": "AudioHub", "price": "279.00", "found_on": "2026-11-20"},
            {"shop": "SoundShop", "price": "299.00", "found_on": "2026-11-21"},
            {"shop": "TechMarkt", "price": "289.99", "found_on": "2026-11-21"},
        ],
    }


def test_price_history_before_any_save_is_empty_not_invented(tmp_path: Path) -> None:
    (result,) = run_tools(tmp_path, [call("get_price_history"), "ok"])
    assert result == {"type": "price_history", "product_id": SONY, "points": []}


def test_get_cached_deal_hit_carries_when_it_was_found(tmp_path: Path) -> None:
    results = run_tools(tmp_path, [call("save_deal"), call("get_cached_deal"), "ok"])
    hit = results[1]
    assert hit["type"] == "deal"
    assert hit["best"]["shop"] == "AudioHub" and hit["best"]["total_cost"] == "268.99"
    assert hit["cached"] is True
    assert hit["cached_at"] == "2026-11-22T10:00:00Z"


def test_get_cached_deal_without_a_save_is_a_miss(tmp_path: Path) -> None:
    (result,) = run_tools(tmp_path, [call("get_cached_deal"), "ok"])
    assert result["type"] == "cache_miss"


def test_cached_deal_of_other_held_benefits_is_not_reused(tmp_path: Path) -> None:
    run_tools(tmp_path, [call("save_deal"), "ok"], held=())
    (result,) = run_tools(
        tmp_path, [call("get_cached_deal"), "ok"], held=("soundshop-student",)
    )
    assert result["type"] == "cache_miss"


def test_save_deal_with_the_benefits_question_unanswered_saves_nothing(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(benefits_answered=False))
    tools = make_tools(
        load_catalog(), store, lambda: DAY, deal_cache=DealCache(tmp_path / "app.sqlite")
    )
    graph = build_graph(
        ScriptedChatModel(script=[call("save_deal"), call("get_cached_deal", 2), "ok"]),
        InMemorySaver(),
        "p",
        tools,
    )
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 20}
    state = asyncio.run(graph.ainvoke({"messages": [("user", "hi")]}, config))
    saved, cached = [json.loads(str(m.content)) for m in state["messages"] if isinstance(m, ToolMessage)]
    assert saved["saved"] is False
    assert cached["type"] == "cache_miss"


def test_unknown_product_id_is_not_saved_or_cached(tmp_path: Path) -> None:
    bad = tool_call("save_deal", {"product_id": "nope"}, "c-bad")
    (result,) = run_tools(tmp_path, [bad, "ok"])
    assert result["type"] == "none"


# --- the HTTP API (acceptance: fresh cache, expired cache, stale price) ---


class Clock:
    def __init__(self, now: datetime, today: date) -> None:
        self.now = now
        self.today = today


# Router says deal; the model asks the cache first, then (on a miss) computes and saves.
FULL_FLOW: list[str | AIMessage] = [
    route_to("deal"),
    call("get_cached_deal"),
    call("compute_total_cost"),
    call("save_deal"),
    "Here is the deal.",
]
CACHE_ONLY: list[str | AIMessage] = [route_to("deal"), call("get_cached_deal"), "From the cache."]


def api(
    tmp_path: Path, script: list[str | AIMessage], clock: Clock, sample: bool = False
) -> TestClient:
    """The sample catalog is reference data and never stale, so by default these tests use the
    same data marked as a live catalog (its price dates are fixed, so they age with `clock`)."""
    model = ScriptedChatModel(script=script)
    app = create_app(
        make_settings(tmp_path),
        model,
        "demo",
        now_fn=lambda: clock.now,
        today_fn=lambda: clock.today,
        catalog=replace(load_catalog(), sample=sample),
    )
    client = TestClient(app)
    client.__enter__()
    client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
    return client


def deal_results(client: TestClient, conversation: str) -> list[dict[str, Any]]:
    response = client.post(f"/conversations/{conversation}/messages", json={"text": "XM5 price?"})
    return [d for name, d in parse_sse(response.text) if name == "result"]


def test_fresh_cached_deal_is_reused_and_says_when_it_was_found(tmp_path: Path) -> None:
    clock = Clock(SAVED_AT, DAY)
    with api(tmp_path, [*FULL_FLOW, *CACHE_ONLY], clock) as client:
        (first,) = deal_results(client, "c1")
        clock.now = SAVED_AT + timedelta(hours=23, minutes=59)
        (second,) = deal_results(client, "c2")
    assert "cached" not in first
    assert second["cached"] is True
    assert second["cached_at"] == "2026-11-22T10:00:00Z"
    assert second["best"]["total_cost"] == first["best"]["total_cost"] == "268.99"


def test_expired_cached_deal_is_not_reused_and_is_found_again(tmp_path: Path) -> None:
    clock = Clock(SAVED_AT, DAY)
    with api(tmp_path, [*FULL_FLOW, *FULL_FLOW], clock) as client:
        deal_results(client, "c1")
        clock.now = SAVED_AT + timedelta(hours=24, seconds=1)
        (second,) = deal_results(client, "c2")
    assert "cached" not in second
    assert second["best"]["total_cost"] == "268.99"


def test_stale_price_carries_a_visible_warning(tmp_path: Path) -> None:
    clock = Clock(SAVED_AT, date(2026, 11, 27))  # AudioHub price found 2026-11-20: 7 days old
    with api(tmp_path, FULL_FLOW, clock) as client:
        (card_out,) = deal_results(client, "c1")
    assert "AudioHub" in card_out["warning"] and "7 days old" in card_out["warning"]


def test_sample_catalog_prices_never_go_stale_with_the_calendar(tmp_path: Path) -> None:
    clock = Clock(SAVED_AT, date(2027, 6, 1))  # months after the fixed sample dates
    with api(tmp_path, FULL_FLOW, clock, sample=True) as client:
        (card_out,) = deal_results(client, "c1")
    assert card_out["warning"] is None and card_out["sample"] is True


def test_price_at_the_limit_has_no_warning(tmp_path: Path) -> None:
    clock = Clock(SAVED_AT, date(2026, 11, 23))  # 3 days old, the shipped limit
    with api(tmp_path, FULL_FLOW, clock) as client:
        (card_out,) = deal_results(client, "c1")
    assert card_out["warning"] is None


def test_cached_deal_is_warned_when_its_price_has_gone_stale_since(tmp_path: Path) -> None:
    clock = Clock(SAVED_AT, DAY)
    with api(tmp_path, [*FULL_FLOW, *CACHE_ONLY], clock) as client:
        (first,) = deal_results(client, "c1")
        clock.now = SAVED_AT + timedelta(hours=1)
        clock.today = date(2026, 11, 27)
        (second,) = deal_results(client, "c2")
    assert first["warning"] is None
    assert second["cached"] is True and "7 days old" in second["warning"]

