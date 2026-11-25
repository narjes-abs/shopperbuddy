"""General advice when no tool finds data: a labelled free answer, never a price, card or shop."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel, tool_call
from fastapi.testclient import TestClient
from langchain_core.messages import HumanMessage
from test_api import make_settings, route_to
from test_conversation_state import demo, outcome_of, post, state

from shopperbuddy.agent import ADVICE_FALLBACK, DEMO_ADVICE, is_advice
from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import demo_route
from shopperbuddy.guard import has_price, strip_prices

PRICED_ADVICE = (
    "General advice, not checked prices.\n"
    "- Look for a warm, windproof shell.\n"
    "- Good ones cost about €199 in most shops.\n"
    "- Budget models start at 49,99 EUR. Check the return terms.\n"
    "- Expect $120 or so."
)


@pytest.mark.parametrize(
    "text", ["€199", "€ 1.299,00", "199 €", "49,99 EUR", "$20", "USD 15", "20 dollars", "£5", "1.5k EUR", "EUR199"]
)
def test_a_currency_amount_counts_as_a_price(text: str) -> None:
    assert has_price(f"It is {text} today.")


@pytest.mark.parametrize(
    "text", ["Pick 2 or 3 shops.", "A 15.6 inch screen.", "Look in Europe 5 times.", "Ask the euro shop.", "It weighs 2 pounds."]
)
def test_numbers_without_a_currency_are_not_prices(text: str) -> None:
    assert not has_price(text)


def test_strip_prices_drops_each_priced_sentence_and_keeps_the_rest() -> None:
    kept = strip_prices(PRICED_ADVICE)
    assert not has_price(kept)
    assert kept == "General advice, not checked prices.\n- Look for a warm, windproof shell.\n- Check the return terms."


def test_strip_prices_leaves_text_without_a_price_as_it_is() -> None:
    text = "Pick a warm one \N{WOMAN}\N{ZERO WIDTH JOINER}\N{PERSONAL COMPUTER}. Try it on."
    assert strip_prices(text) == text


def test_strip_prices_leaves_nothing_when_every_sentence_has_a_price() -> None:
    assert strip_prices("Costs €10. Or $12.") == ""


def advice_texts(messages: list[dict[str, Any]]) -> list[str]:
    return [m["text"] for m in messages if m.get("advice")]


def test_a_product_found_nowhere_gets_labelled_advice_with_no_price_and_no_card(tmp_path: Path) -> None:
    model = ScriptedChatModel(
        script=[
            route_to("deal"),
            tool_call("get_product", {"query": "Zorbix Q7"}),
            "I could not find the Zorbix Q7.",
            PRICED_ADVICE,
        ]
    )
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        events = post(client, "Best price for a Zorbix Q7", progress=True)
        history = client.get("/conversations/c1").json()
    final = events[-1][1]
    assert outcome_of(events) == "none" and final["advice"] is True
    assert final["card"] is None
    streamed = "".join(d["text"] for n, d in events if n == "token")
    assert "199" not in streamed and "120" not in streamed and not has_price(final["text"])
    assert "warm, windproof shell" in final["text"]
    (advice,) = advice_texts(history["messages"])
    assert not has_price(advice) and history["outcome"] == "none"


def test_a_general_question_gets_advice_without_tools(tmp_path: Path) -> None:
    model = ScriptedChatModel(script=[route_to("advice"), "General advice: check the warmth rating. About €150."])
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        events = post(client, "What should I look for in a winter jacket?")
        after = state(client)
    assert events[-1][1]["advice"] is True
    assert "".join(d["text"] for n, d in events if n == "token") == "General advice: check the warmth rating."
    assert not any(n == "result" for n, _ in events)
    assert outcome_of(events) == "clarify"  # nothing was searched, so no sad pig
    assert after["goal"] == "advice"


def test_advice_that_is_all_prices_falls_back_to_the_fixed_line(tmp_path: Path) -> None:
    model = ScriptedChatModel(script=[route_to("advice"), "About €150. Or $99."])
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        events = post(client, "What should I look for in a winter jacket?")
    assert "".join(d["text"] for n, d in events if n == "token") == ADVICE_FALLBACK


def test_a_general_question_mid_search_gets_advice_and_the_search_goes_on(tmp_path: Path) -> None:
    with demo(tmp_path) as client:
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        assert outcome_of(post(client, "Best price for Sony WH-1000XM5")) == "found"
        asked = post(client, "What should I look for in a winter jacket?")
        assert asked[-1][1]["advice"] is True
        assert state(client)["goal"] == "deal"
        nudged = post(client, "any cheaper?")
    assert nudged[-1][1]["advice"] is False and outcome_of(nudged) == "found"


class FailsOnAdvice(ScriptedChatModel):
    def _stream(self, messages: Any, *args: Any, **kwargs: Any) -> Any:
        if self.cursor == len(self.script):
            raise RuntimeError("provider down")
        yield from super()._stream(messages, *args, **kwargs)


def test_a_failed_advice_call_sends_the_fixed_line_and_keeps_outcome_none(tmp_path: Path) -> None:
    model = FailsOnAdvice(script=[route_to("deal"), tool_call("get_product", {"query": "Zorbix Q7"}), "Not found."])
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        events = post(client, "Best price for a Zorbix Q7", progress=True)
    final = events[-1][1]
    assert events[-1][0] == "final" and final["outcome"] == "none" and final["advice"] is True
    assert final["text"].endswith(ADVICE_FALLBACK)


def test_demo_not_found_product_gets_the_demo_advice_and_outcome_none(tmp_path: Path) -> None:
    with demo(tmp_path) as client:
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        events = post(client, "Best price for a Zorblax 9000")
        messages = client.get("/conversations/c1").json()["messages"]
    assert outcome_of(events) == "none" and events[-1][1]["advice"] is True
    assert advice_texts(messages) == [DEMO_ADVICE]


def test_demo_general_question_routes_to_advice() -> None:
    catalog = load_catalog()
    assert demo_route([HumanMessage("What should I look for in a winter jacket?")], catalog) == "advice"
    assert demo_route([HumanMessage("hello there")], catalog) == "unclear"


def test_a_known_product_gets_its_card_and_no_advice(tmp_path: Path) -> None:
    with demo(tmp_path) as client:
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        events = post(client, "Best price for Sony WH-1000XM5")
        graph_messages = state(client)["messages"]
    assert outcome_of(events) == "found" and events[-1][1]["advice"] is False
    assert any(n == "result" and d["type"] == "deal" for n, d in events)
    assert not any(is_advice(m) for m in graph_messages)
