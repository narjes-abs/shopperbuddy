"""Ask about a product (UX 11): `about` on a message, in the history, and `prompts` on the page."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel
from fastapi.testclient import TestClient
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGenerationChunk
from test_api import make_settings, parse_sse, route_to

from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel, demo_step

SONY_ABOUT = {"kind": "product", "id": "sony-wh1000xm5"}
SONY_NAME = {"kind": "product", "id": "sony-wh1000xm5", "name": "Sony WH-1000XM5"}
CATALOG = load_catalog()


def demo_client(tmp_path: Path) -> TestClient:
    client = TestClient(create_app(make_settings(tmp_path), DemoChatModel(catalog=CATALOG), "demo"))
    client.__enter__()
    client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
    return client


def post(client: TestClient, text: str, about: Any = None, conversation_id: str = "c1") -> Any:
    body: dict[str, Any] = {"text": text}
    if about is not None:
        body["about"] = about
    return client.post(f"/conversations/{conversation_id}/messages", json=body)


def test_a_message_about_a_product_streams_its_deal(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        events = parse_sse(post(client, "Is it a good price?", SONY_ABOUT).text)
    result = next(data for name, data in events if name == "result")
    assert result["type"] == "deal"
    assert result["best"]["shop"] == "AudioHub"
    assert result["best"]["total_cost"] == "268.99"


def test_history_and_list_carry_about_and_the_title_stays_the_question(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        post(client, "Is it a good price?", SONY_ABOUT)
        history = client.get("/conversations/c1").json()
        (item,) = client.get("/conversations").json()["conversations"]
    assert history["about"] == SONY_NAME
    assert item["about"] == SONY_NAME
    assert item["title"] == "Is it a good price?"


def test_a_conversation_without_about_has_none(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        post(client, "Best price for Sony WH-1000XM5")
        assert client.get("/conversations/c1").json()["about"] is None


@pytest.mark.parametrize(
    "about",
    [
        {"kind": "product", "id": "no-such-product"},
        {"kind": "trend", "id": "sony-wh1000xm5"},
        {"kind": "product", "id": "Bad Id!"},
        {"kind": "product"},
    ],
)
def test_a_bad_about_answers_422(tmp_path: Path, about: dict[str, str]) -> None:
    with demo_client(tmp_path) as client:
        assert post(client, "Is it a good price?", about).status_code == 422
        assert client.get("/conversations").json()["conversations"] == []


def test_about_on_a_later_message_is_ignored(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        post(client, "Is it a good price?", SONY_ABOUT)
        post(client, "And now?", {"kind": "product", "id": "bose-qc-ultra"})
        assert client.get("/conversations/c1").json()["about"] == SONY_NAME


def test_about_on_a_later_message_is_not_validated_when_the_stored_one_wins(tmp_path: Path) -> None:
    unknown = {"kind": "product", "id": "no-such-product"}
    with demo_client(tmp_path) as client:
        post(client, "Is it a good price?", SONY_ABOUT)
        assert post(client, "And now?", unknown).status_code == 200
        assert client.get("/conversations/c1").json()["about"] == SONY_NAME


def test_about_on_a_later_message_of_a_plain_conversation_is_not_validated(tmp_path: Path) -> None:
    unknown = {"kind": "product", "id": "no-such-product"}
    with demo_client(tmp_path) as client:
        post(client, "Best price for Sony WH-1000XM5")
        assert post(client, "And now?", unknown).status_code == 200
        assert client.get("/conversations/c1").json()["about"] is None


class RecordingModel(ScriptedChatModel):
    seen: list[list[str]] = []

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        self.seen.append([f"{type(m).__name__}: {m.content}" for m in messages])
        yield from super()._stream(messages, stop, run_manager, **kwargs)


def test_the_model_is_told_the_name_and_no_catalog_fact(tmp_path: Path) -> None:
    model = RecordingModel(script=[route_to("deal"), AIMessage(content="ok")], seen=[])
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        post(client, "Is it comfy?", SONY_ABOUT)
    lines = [line for call in model.seen for line in call]
    assert "SystemMessage: The shopper is asking about the catalog product Sony WH-1000XM5." in lines
    for fact in ("268.99", "279.00", "AudioHub"):
        assert not any(fact in line for line in lines)


def test_no_about_means_no_line(tmp_path: Path) -> None:
    model = RecordingModel(script=[route_to("deal"), AIMessage(content="ok")], seen=[])
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        post(client, "Is it comfy?")
    assert not any("asking about" in line for call in model.seen for line in call)


def named(text: str, about: str | None = None) -> AIMessage:
    from langchain_core.messages import HumanMessage, SystemMessage

    system = [SystemMessage(f"The shopper is asking about the catalog product {about}.")] if about else []
    return demo_step([*system, HumanMessage(text)], CATALOG)


def test_demo_alternatives_calls_search_for_the_category() -> None:
    (call,) = named("Cheaper alternatives to Sony WH-1000XM5").tool_calls
    assert call["name"] == "search_products"
    assert call["args"]["need"] == "headphones"


def test_demo_unnamed_question_about_a_product_looks_that_product_up() -> None:
    (call,) = named("Is it comfy?", about="Sony WH-1000XM5").tool_calls
    assert (call["name"], call["args"]) == ("get_product", {"query": "Sony WH-1000XM5"})


def test_demo_unnamed_question_without_about_keeps_the_demo_text() -> None:
    assert named("Is it comfy?").tool_calls == []


def prompts_of(client: TestClient, product_id: str) -> list[dict[str, str]]:
    return list(client.get(f"/products/{product_id}").json()["prompts"])


def test_prompts_on_a_fresh_profile(tmp_path: Path) -> None:
    with TestClient(create_app(make_settings(tmp_path), DemoChatModel(catalog=CATALOG), "demo")) as client:
        found = prompts_of(client, "sony-wh1000xm5")
    assert [(p["id"], p["text"]) for p in found] == [
        ("my_discounts", "Best price for Sony WH-1000XM5 with my discounts"),
        ("alternatives", "Cheaper alternatives to Sony WH-1000XM5"),
    ]
    assert [p["label"] for p in found] == ["Do my discounts apply?", "Cheaper alternatives?"]


def test_my_discounts_is_gone_once_the_benefits_are_answered(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        assert [p["id"] for p in prompts_of(client, "sony-wh1000xm5")] == ["alternatives"]


def test_every_prompt_leads_to_a_card(tmp_path: Path) -> None:
    with TestClient(create_app(make_settings(tmp_path), DemoChatModel(catalog=CATALOG), "demo")) as client:
        for product in CATALOG.products:
            for prompt in prompts_of(client, product.id):
                about = {"kind": "product", "id": product.id}
                events = parse_sse(post(client, prompt["text"], about, f"c-{product.id}-{prompt['id']}").text)
                kinds = {data["type"] for name, data in events if name == "result"}
                assert kinds & {"deal", "question", "compare"}, (product.id, prompt)


def test_no_my_discounts_when_no_shop_benefit_applies(tmp_path: Path) -> None:
    with TestClient(create_app(make_settings(tmp_path), DemoChatModel(catalog=CATALOG), "demo")) as client:
        assert [p["id"] for p in prompts_of(client, "macbook-air-13-m3")] == ["alternatives"]


def test_alternatives_needs_two_other_products_in_the_category() -> None:
    from dataclasses import replace
    from datetime import date

    from shopperbuddy.deals import product_detail
    from shopperbuddy.profile import Profile

    def ids(catalog: Any) -> list[str]:
        detail = product_detail(catalog, "macbook-air-13-m3", Profile(benefits_answered=True), date(2026, 11, 22))
        assert detail is not None
        return [p["id"] for p in detail.prompts]

    others = [p for p in CATALOG.products if p.category == "laptops" and p.id != "macbook-air-13-m3"]
    two = replace(CATALOG, products=tuple(p for p in CATALOG.products if p.category != "laptops" or p.id == "macbook-air-13-m3" or p in others))
    one = replace(CATALOG, products=tuple(p for p in CATALOG.products if p.category != "laptops" or p.id in {"macbook-air-13-m3", others[0].id}))
    assert ids(two) == ["alternatives"]
    assert ids(one) == []
