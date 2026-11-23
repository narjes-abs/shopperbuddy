"""Discovery follow-ups through the API with the Demo model: add or drop a metric, and the
hand-off from the list to Deal search."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_flow_api import demo_client, post, results

FLIGHTS = "Headphones for flights under €300"


def answered(client: TestClient) -> None:
    client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})


def compare_then(tmp_path: Path, *texts: str) -> list[dict[str, Any]]:
    """Results of the last message, after the flights list."""
    with demo_client(tmp_path) as client:
        answered(client)
        post(client, FLIGHTS)
        events: list[tuple[str, Any]] = []
        for text in texts:
            events = post(client, text)
    return results(events)


def test_dropping_a_metric_gives_a_new_list_with_the_rest(tmp_path: Path) -> None:
    (card,) = compare_then(tmp_path, "Drop battery life")
    assert card["type"] == "compare"
    assert card["metrics"] == ["noise cancelling"]
    assert card["need"] == FLIGHTS
    assert card["budget"] == "300.00"  # the budget of the first list stays
    assert len(card["items"]) == 4


def test_adding_a_metric_keeps_the_ones_already_used(tmp_path: Path) -> None:
    (card,) = compare_then(tmp_path, "Also consider comfort")
    assert card["metrics"] == ["noise cancelling", "battery life", "comfort"]


def test_changes_add_up_over_turns(tmp_path: Path) -> None:
    (card,) = compare_then(tmp_path, "Add comfort", "Drop battery life")
    assert card["metrics"] == ["noise cancelling", "comfort"]


def test_dropping_the_last_metric_is_refused_and_no_list_is_shown(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        post(client, "Headphones for flights")
        post(client, "Drop battery life")
        events = post(client, "Without noise cancelling")
    assert results(events) == []  # a refusal is a step, not a card
    text = "".join(d["text"] for n, d in events if n == "token")
    assert text.startswith("I cannot judge by that")


@pytest.mark.parametrize("text", ["Drop the price", "Add colour"])
def test_a_metric_the_category_lacks_changes_nothing(tmp_path: Path, text: str) -> None:
    assert compare_then(tmp_path, text) == []


def test_choosing_by_name_hands_off_to_a_deal_card(tmp_path: Path) -> None:
    (card,) = compare_then(tmp_path, "I'll take the Bose QC Ultra")
    assert card["type"] == "deal"
    assert card["product"]["name"] == "Bose QC Ultra"


def test_the_best_one_hands_off_the_best_fit_of_the_list(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        answered(client)
        (compare,) = results(post(client, FLIGHTS))
        (deal,) = results(post(client, "Show me the best one"))
    best = next(i for i in compare["items"] if i["best_fit"])
    assert deal["type"] == "deal"
    assert deal["product"]["id"] == best["product"]["id"]


def test_the_best_one_without_a_list_is_not_a_hand_off(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        events = post(client, "Show me the best one")
    assert results(events) == []


def test_configured_default_metrics_reach_the_list_through_the_api(tmp_path: Path) -> None:
    from dataclasses import replace

    from test_api import make_settings

    from shopperbuddy.api import create_app
    from shopperbuddy.catalog import load_catalog
    from shopperbuddy.chat_models import DemoChatModel

    settings = replace(make_settings(tmp_path), default_metrics={"headphones": ("comfort",)})
    app = create_app(settings, DemoChatModel(catalog=load_catalog()), "demo")
    with TestClient(app) as client:
        (card,) = results(post(client, "Headphones please"))
    assert card["metrics"] == ["comfort"]


def test_the_tool_tells_the_agent_which_metrics_each_category_has(tmp_path: Path) -> None:
    from datetime import date

    from shopperbuddy.catalog import load_catalog
    from shopperbuddy.profile import ProfileStore
    from shopperbuddy.tools import make_tools

    tools = make_tools(load_catalog(), ProfileStore(tmp_path / "a.sqlite"), lambda: date(2026, 11, 21))
    search = next(t for t in tools if t.name == "search_products")
    assert "headphones: noise cancelling, battery life, comfort" in search.description
    assert "laptops: performance, battery life, portability" in search.description


def test_after_a_refusal_the_last_list_is_still_there_to_change(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        post(client, "Headphones for flights")
        post(client, "Drop battery life")
        post(client, "Without noise cancelling")  # refused: it is the last metric
        (card,) = results(post(client, "Add comfort"))
    assert card["type"] == "compare"
    assert card["metrics"] == ["noise cancelling", "comfort"]


def test_router_note_about_the_list_survives_a_refusal() -> None:
    import json

    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    from shopperbuddy.agent import LIST_NOTE, classifier_input

    messages = [
        HumanMessage("headphones"),
        ToolMessage(json.dumps({"type": "compare"}), tool_call_id="1"),
        AIMessage("here"),
        HumanMessage("drop comfort"),
        ToolMessage(json.dumps({"type": "unknown_metric"}), tool_call_id="2"),
        AIMessage("cannot"),
        HumanMessage("add comfort"),
    ]
    assert [m.content for m in classifier_input(messages)] == [LIST_NOTE, "add comfort"]


def test_a_default_metric_the_catalog_lacks_is_a_config_error_at_startup(tmp_path: Path) -> None:
    from dataclasses import replace

    from test_api import make_settings

    from shopperbuddy.api import create_app
    from shopperbuddy.catalog import load_catalog
    from shopperbuddy.chat_models import DemoChatModel

    for bad, setting in [
        ({"headphones": ("colour",)}, r"discovery\.default_metrics\.headphones.*colour"),
        ({"garden hoses": ("comfort",)}, r"discovery\.default_metrics\.garden hoses"),
    ]:
        settings = replace(make_settings(tmp_path), default_metrics=bad)
        with pytest.raises(ValueError, match=setting):
            create_app(settings, DemoChatModel(catalog=load_catalog()), "demo")
