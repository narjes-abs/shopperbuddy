"""Chat model choice (Demo vs OpenRouter) and the Demo model's routing and streaming."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace

import pytest
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage

from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import demo_step, make_chat_model
from shopperbuddy.config import DEFAULT_CONFIG, Settings, load_settings

CATALOG = load_catalog()
NONE_TEXT = "That is not in the sample catalog. Try a product like the Sony headphones."
OTHER_TEXT = (
    "I am the Demo model and know only the sample catalog. Try asking for the best price of "
    "the Sony headphones, or for headphones for flights under a budget."
)
OFFER_TEXT = "Here is what I know about this offer."
SONY = {"id": "sony-wh1000xm5", "name": "Sony WH-1000XM5"}


def settings(key: str | None) -> Settings:
    return replace(load_settings(DEFAULT_CONFIG, env={}), model_api_key=key)


def card_message(card: dict[str, object]) -> ToolMessage:
    return ToolMessage(content=json.dumps(card), tool_call_id="demo-1")


def step(*messages: BaseMessage) -> AIMessage:
    return demo_step(list(messages), CATALOG)


def test_default_config_file_loads() -> None:
    assert load_settings(DEFAULT_CONFIG, env={}).iteration_limit == 12


def test_no_key_gives_demo_model() -> None:
    _, kind = make_chat_model(settings(None), CATALOG)
    assert kind == "demo"


def test_key_gives_openrouter_model() -> None:
    _, kind = make_chat_model(settings("k"), CATALOG)
    assert kind == "openrouter"


@pytest.mark.parametrize(
    ("card", "text"),
    [
        ({"type": "deal"}, "Here is the lowest total cost I found in the sample catalog."),
        ({"type": "question"}, "One thing first, so the total is right."),
        (
            {"type": "compare"},
            "Here are the best fits from the sample catalog. Tap a card for details.",
        ),
        ({"type": "none", "message": "Not in the catalog, and no price source lists it."}, NONE_TEXT),
        ({"type": "offer"}, OFFER_TEXT),
    ],
)
def test_rule_1_tool_message_gets_reply_by_card_type(card: dict[str, object], text: str) -> None:
    reply = step(HumanMessage("x"), card_message(card))
    assert reply.content == text
    assert not reply.tool_calls


def test_rule_2_named_product_calls_get_product() -> None:
    reply = step(HumanMessage("Best price for Sony WH-1000XM5"))
    (call,) = reply.tool_calls
    assert (call["name"], call["args"]) == ("get_product", {"query": "Sony WH-1000XM5"})
    assert call["id"] == "demo-1"


def test_rule_3_answer_after_question_card_calls_compute_total_cost() -> None:
    question = card_message({"type": "question", "product": SONY})
    reply = step(
        HumanMessage("Best price for Sony"), question, AIMessage("ok"), HumanMessage("No discounts")
    )
    first, second = reply.tool_calls  # computed and saved in one round
    assert (first["name"], first["args"]) == ("compute_total_cost", {"product_id": "sony-wh1000xm5"})
    assert (second["name"], second["args"]) == ("save_deal", {"product_id": "sony-wh1000xm5"})
    assert first["id"] != second["id"]


def test_category_after_open_question_calls_search_products_not_the_question_again() -> None:
    # Review R3: an open question must not trap a shopper who asks for something else.
    question = card_message({"type": "question", "product": SONY})
    reply = step(
        HumanMessage("Best price for Sony"),
        question,
        AIMessage("ok"),
        HumanMessage("Headphones for flights under €300"),
    )
    (call,) = reply.tool_calls
    assert call["name"] == "search_products"


def test_rule_4_category_calls_search_products_with_budget() -> None:
    reply = step(HumanMessage("Headphones for flights under €300"))
    (call,) = reply.tool_calls
    assert call["name"] == "search_products"
    assert call["args"] == {"need": "Headphones for flights under €300", "budget": "300"}


def test_rule_4_category_without_budget_passes_none() -> None:
    (call,) = step(HumanMessage("Some laptop please")).tool_calls
    assert call["args"]["budget"] is None


def test_an_offer_conversation_calls_get_trend_with_the_id_and_nothing_else() -> None:
    from langchain_core.messages import SystemMessage

    system = SystemMessage("The shopper is asking about the outside offer with id live:a:0123456789.")
    (call,) = step(system, HumanMessage("Is it good for flights?")).tool_calls
    assert (call["name"], call["args"]) == ("get_trend", {"id": "live:a:0123456789"})


def test_rule_5_unknown_text_gets_the_demo_text() -> None:
    reply = step(HumanMessage("hello there"))
    assert reply.content == OTHER_TEXT
    assert not reply.tool_calls


def test_a_price_ask_for_an_unknown_product_looks_it_up_so_the_tool_says_not_found() -> None:
    (call,) = step(HumanMessage("Best price for a Zorblax 9000")).tool_calls
    assert (call["name"], call["args"]) == ("get_product", {"query": "Zorblax 9000"})


def test_rule_1_and_5_texts_have_no_digits_or_currency() -> None:
    assert not re.search(r"[0-9€$£]", NONE_TEXT + OTHER_TEXT + OFFER_TEXT)


def test_demo_reply_streams_word_by_word() -> None:
    model, _ = make_chat_model(settings(None), CATALOG)

    async def collect() -> list[str]:
        return [str(c.content) async for c in model.astream([HumanMessage("hello")])]

    chunks = asyncio.run(collect())
    assert len(chunks) > 1
    assert "".join(chunks) == OTHER_TEXT


def test_demo_model_streams_tool_call_with_demo_id() -> None:
    model, _ = make_chat_model(settings(None), CATALOG)

    async def collect() -> list[AIMessage]:
        return [m async for m in model.astream([HumanMessage("Best price for Sony WH-1000XM5")])]

    chunks = asyncio.run(collect())
    merged = chunks[0]
    for chunk in chunks[1:]:
        merged = merged + chunk  # type: ignore[assignment]
    (call,) = merged.tool_calls
    assert call["id"] == "demo-1"
    assert call["args"] == {"query": "Sony WH-1000XM5"}
