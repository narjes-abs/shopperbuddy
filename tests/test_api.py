"""The streaming HTTP API, tested through TestClient with a fake chat model."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from conftest import ScriptedChatModel, tool_call
from fastapi.testclient import TestClient
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult

from shopperbuddy.api import create_app
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.catalog import load_catalog
from shopperbuddy.config import ModelChoice, Settings

REPLY = "Hello there shopper"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        model_name="test-model",
        model_base_url="http://localhost:0",
        system_prompt="You are a test assistant.",
        iteration_limit=14,
        threads_path=tmp_path / "data" / "threads.sqlite",
        app_path=tmp_path / "data" / "app.sqlite",
        model_api_key=None,
    )


def route_to(goal: str) -> AIMessage:
    """The router's classification call: every non-Demo turn starts with one."""
    return tool_call("Route", {"goal": goal}, "route-1")


def fake_model(reply: str = REPLY) -> ScriptedChatModel:
    return ScriptedChatModel(script=[route_to("unclear"), reply])


def parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.strip().split("\n\n"):
        name = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = line[len("data: ") :]
        events.append((name, json.loads(data)))
    return events


def test_message_streams_tokens_then_done(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path), fake_model(), "demo")
    with TestClient(app) as client:
        response = client.post("/conversations/c1/messages", json={"text": "hi"})
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)
    tokens = [data["text"] for name, data in events if name == "token"]
    assert "".join(tokens) == REPLY
    assert events[-1] == ("done", {"conversation_id": "c1", "model": "demo", "outcome": "clarify", "advice": False})


def test_history_survives_a_restart_on_the_same_threads_file(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    with TestClient(create_app(settings, fake_model(), "demo")) as client_a:
        client_a.post("/conversations/c1/messages", json={"text": "hi"})
    with TestClient(create_app(settings, fake_model(), "demo")) as client_b:
        response = client_b.get("/conversations/c1")
        unknown = client_b.get("/conversations/nobody")
    assert response.json() == {
        "conversation_id": "c1",
        "messages": [
            {"role": "shopper", "text": "hi", "card": None, "advice": False},
            {"role": "assistant", "text": REPLY, "card": None, "advice": False},
        ],
        "pending_question": None,
        "about": None,
        "outcome": "clarify",
    }
    assert unknown.status_code == 200
    assert unknown.json() == {
        "conversation_id": "nobody", "messages": [], "pending_question": None, "about": None, "outcome": None
    }


def test_bad_conversation_id_and_blank_text_are_rejected(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path), fake_model(), "demo")
    with TestClient(app) as client:
        bad_id = client.post("/conversations/bad%20id!/messages", json={"text": "hi"})
        blank = client.post("/conversations/c1/messages", json={"text": "   "})
    assert bad_id.status_code == 422
    assert blank.status_code == 422


class RaisingChatModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "raising"

    def bind_tools(self, tools: Any, **kwargs: Any) -> RaisingChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise RuntimeError("boom")

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        raise RuntimeError("boom")


def test_a_failing_model_ends_the_stream_with_one_safe_error_event(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path), RaisingChatModel(), "demo")
    with TestClient(app) as client:
        response = client.post("/conversations/c1/messages", json={"text": "hi"})
    assert parse_sse(response.text) == [
        ("error", {"message": "The assistant could not answer. Please try again."})
    ]
    assert "boom" not in response.text
    assert "Traceback" not in response.text


def test_health_reports_the_model_kind(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path), fake_model(), "demo")
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.json() == {"status": "ok", "model": "demo", "model_id": "demo", "catalog_version": "sample", "deal_fresh_hours": 24, "max_message_chars": 500}


def test_deal_search_turn_emits_one_status_before_the_first_result(tmp_path: Path) -> None:
    script: list[str | AIMessage] = [
        route_to("deal"),
        tool_call("compute_total_cost", {"product_id": "sony-wh1000xm5"}),
        "Here you go",
    ]
    app = create_app(make_settings(tmp_path), ScriptedChatModel(script=script), "demo")
    with TestClient(app) as client:
        response = client.post("/conversations/s1/messages", json={"text": "price?"})
    names = [name for name, _ in parse_sse(response.text)]
    statuses = [data for name, data in parse_sse(response.text) if name == "status"]
    assert statuses == [{"phase": "searching"}]
    assert names.index("status") < names.index("result")


def test_plain_reply_emits_no_status(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path), fake_model(), "demo")
    with TestClient(app) as client:
        response = client.post("/conversations/s2/messages", json={"text": "hi"})
    assert "status" not in [name for name, _ in parse_sse(response.text)]


def test_unknown_product_streams_a_none_result_but_history_omits_it(tmp_path: Path) -> None:
    script: list[str | AIMessage] = [
        route_to("deal"),
        tool_call("get_product", {"query": "Zorblax 9000"}),
        "Not found",
    ]
    app = create_app(make_settings(tmp_path), ScriptedChatModel(script=script), "demo")
    with TestClient(app) as client:
        response = client.post("/conversations/n1/messages", json={"text": "zorblax?"})
        history = client.get("/conversations/n1").json()
    results = [data for name, data in parse_sse(response.text) if name == "result"]
    assert [r["type"] for r in results] == ["none"]
    assert all((m["card"] or {}).get("type") != "none" for m in history["messages"])


# --- Model allow-list and switch (UX 07) ---

CHOICES = (
    ModelChoice("fake-a", "Model A", "openrouter"),
    ModelChoice("fake-b", "Model B", "openrouter"),
    ModelChoice("demo", "Demo model", "demo"),
)


def passing(reply: str) -> ScriptedChatModel:
    """Passes the model check (text, then a `ping` call), then answers a turn with `reply`."""
    return ScriptedChatModel(script=["ok", tool_call("ping", {}), route_to("unclear"), reply])


def panel_app(
    tmp_path: Path, panel: bool = True, models: dict[str, BaseChatModel] | None = None
) -> Any:
    from dataclasses import replace

    settings = replace(
        make_settings(tmp_path),
        model_api_key="k",
        model_choices=CHOICES,
        developer_panel=panel,
    )
    built = dict(models or {})
    return create_app(
        settings,
        ScriptedChatModel(script=[route_to("unclear"), "start model"]),
        "openrouter",
        model_factory=lambda c, max_retries=None: built.setdefault(c.id, passing(f"from {c.id}")),
    )


def test_panel_off_lists_no_choices_and_refuses_the_switch(tmp_path: Path) -> None:
    with TestClient(panel_app(tmp_path, panel=False)) as client:
        listing = client.get("/models")
        switched = client.put("/models/active", json={"id": "fake-b"})
    assert listing.status_code == 200
    body = listing.json()
    assert (body["panel"], body["choices"]) == (False, [])
    assert body["active"]["id"] == "test-model"
    assert switched.status_code == 403


def test_panel_on_lists_choices_in_config_order_with_the_start_model_active(
    tmp_path: Path,
) -> None:
    with TestClient(panel_app(tmp_path)) as client:
        body = client.get("/models").json()
    assert body["panel"] is True
    assert [c["id"] for c in body["choices"]] == ["fake-a", "fake-b", "demo"]
    assert body["choices"][0] == {"id": "fake-a", "label": "Model A", "backend": "openrouter"}
    assert body["active"] == {"id": "test-model", "label": "test-model", "backend": "openrouter"}


def test_switch_answers_200_and_health_follows(tmp_path: Path) -> None:
    with TestClient(panel_app(tmp_path)) as client:
        response = client.put("/models/active", json={"id": "fake-b"})
        health = client.get("/health").json()
    assert response.status_code == 200
    body = response.json()
    assert body["active"]["id"] == "fake-b"
    assert body["check"]["ok"] is True
    assert health == {"status": "ok", "model": "openrouter", "model_id": "fake-b", "catalog_version": "sample", "deal_fresh_hours": 24, "max_message_chars": 500}


def test_failed_check_answers_409_with_the_reason_and_keeps_the_active_model(
    tmp_path: Path,
) -> None:
    no_tools = ScriptedChatModel(script=["ok", "I cannot call tools"])
    with TestClient(panel_app(tmp_path, models={"fake-b": no_tools})) as client:
        response = client.put("/models/active", json={"id": "fake-b"})
        active = client.get("/models").json()["active"]
    assert response.status_code == 409
    assert response.json()["reason"] == "no_tool_call"
    assert active["id"] == "test-model"


def test_unknown_id_answers_404_and_extra_field_answers_422(tmp_path: Path) -> None:
    with TestClient(panel_app(tmp_path)) as client:
        unknown = client.put("/models/active", json={"id": "not-listed"})
        extra = client.put("/models/active", json={"id": "fake-b", "x": 1})
    assert unknown.status_code == 404
    assert extra.status_code == 422


def test_turn_after_a_switch_uses_the_new_model_and_history_survives(tmp_path: Path) -> None:
    with TestClient(panel_app(tmp_path)) as client:
        first = client.post("/conversations/sw1/messages", json={"text": "hello"})
        client.put("/models/active", json={"id": "fake-b"})
        second = client.post("/conversations/sw1/messages", json={"text": "again"})
        history = client.get("/conversations/sw1").json()["messages"]

    def spoken(text: str) -> str:
        return "".join(d["text"] for n, d in parse_sse(text) if n == "token")

    assert spoken(first.text) == "start model"
    assert spoken(second.text) == "from fake-b"
    assert [(m["role"], m["text"]) for m in history] == [
        ("shopper", "hello"),
        ("assistant", "start model"),
        ("shopper", "again"),
        ("assistant", "from fake-b"),
    ]


def test_switch_to_demo_changes_health_and_the_done_event(tmp_path: Path) -> None:
    models: dict[str, BaseChatModel] = {"demo": DemoChatModel(catalog=load_catalog())}
    with TestClient(panel_app(tmp_path, models=models)) as client:
        response = client.put("/models/active", json={"id": "demo"})
        health = client.get("/health").json()
        turn = client.post("/conversations/d1/messages", json={"text": "hello"})
    assert response.json()["check"]["ok"] is True
    assert (health["model"], health["model_id"]) == ("demo", "demo")
    done = [d for n, d in parse_sse(turn.text) if n == "done"]
    assert done[0]["model"] == "demo"


# --- Product detail (UX 09) ---

SONY = "/products/sony-wh1000xm5"
TODAY_FIXED = date(2026, 11, 21)


def detail_client(tmp_path: Path, held: tuple[str, ...] = (), answered: bool = True) -> TestClient:
    from shopperbuddy.profile import ProfileStore

    settings = make_settings(tmp_path)
    store = ProfileStore(settings.app_path)
    store.save(replace(store.load(), held_benefit_ids=held, benefits_answered=answered))
    app = create_app(settings, fake_model(), "demo", today_fn=lambda: TODAY_FIXED)
    return TestClient(app)


def test_product_detail_fresh_lists_four_offers_cheapest_first(tmp_path: Path) -> None:
    with detail_client(tmp_path) as client:
        body = client.get(SONY).json()
    offers = body["offers"]
    assert [(o["shop"], o["total_cost"]) for o in offers] == [
        ("AudioHub", "268.99"),
        ("TechMarkt", "289.99"),
        ("SoundShop", "299.00"),
        ("CityElectro", "309.00"),
    ]
    assert [o["is_best"] for o in offers] == [True, False, False, False]
    assert (offers[0]["price"], offers[0]["shipping"]) == ("279.00", "4.99")
    assert body["deal"]["best"]["total_cost"] == offers[0]["total_cost"]
    assert body["deal"]["type"] == "deal" and body["deal"]["sample"] is True
    assert [(b["description"], b["amount"]) for b in body["deal"]["breakdown"]] == [
        ("Price at AudioHub", "279.00"),
        ("Coupon BLACKWEEK", "-15.00"),
        ("Shipping", "4.99"),
    ]
    assert set(body["deal"]["breakdown"][0]) == {"description", "amount"}


def test_product_detail_fresh_benefits_and_product(tmp_path: Path) -> None:
    with detail_client(tmp_path) as client:
        body = client.get(SONY).json()
    assert body["product"] == {
        "id": "sony-wh1000xm5",
        "name": "Sony WH-1000XM5",
        "category": "headphones",
        "icon": "🎧",
        "tint": 1,
    }
    assert [p["id"] for p in body["prompts"]] == ["alternatives"]  # UX 11; this client has answered its benefits
    by_id = {b["id"]: b for b in body["benefits"]}
    assert by_id["audiohub-blackweek"] == {
        "id": "audiohub-blackweek",
        "name": "BLACKWEEK",
        "kind": "deal",
        "shop": "AudioHub",
        "held": None,
        "applied": True,
    }
    assert by_id["soundshop-student"] == {
        "id": "soundshop-student",
        "name": "Student discount",
        "kind": "shop_benefit",
        "shop": "SoundShop",
        "held": False,
        "applied": False,
    }


def test_product_detail_with_the_student_discount_held(tmp_path: Path) -> None:
    with detail_client(tmp_path, held=("soundshop-student",)) as client:
        body = client.get(SONY).json()
    assert [(o["shop"], o["total_cost"]) for o in body["offers"][:2]] == [
        ("SoundShop", "259.00"),
        ("AudioHub", "268.99"),
    ]
    by_id = {b["id"]: b for b in body["benefits"]}
    assert (by_id["soundshop-student"]["held"], by_id["soundshop-student"]["applied"]) == (True, True)
    assert by_id["audiohub-blackweek"]["applied"] is False


def test_product_detail_arrival_is_today_plus_delivery_days(tmp_path: Path) -> None:
    days = {"AudioHub": 3, "TechMarkt": 1, "SoundShop": 2, "CityElectro": 2}
    with detail_client(tmp_path) as client:
        offers = client.get(SONY).json()["offers"]
    for row in offers:
        assert row["arrives_on"] == (TODAY_FIXED + timedelta(days=days[row["shop"]])).isoformat()
    assert {o["shop"]: o["found_on"] for o in offers}["AudioHub"] == "2026-11-20"


def test_product_detail_unknown_is_404_and_bad_pattern_is_422(tmp_path: Path) -> None:
    with detail_client(tmp_path) as client:
        assert client.get("/products/not-a-product").status_code == 404
        assert client.get("/products/Bad.Id").status_code == 422
        assert client.get("/products/" + "a" * 65).status_code == 422


def test_product_detail_gives_a_deal_even_when_benefits_are_unanswered(tmp_path: Path) -> None:
    with detail_client(tmp_path, answered=False) as client:
        body = client.get(SONY).json()
    assert body["deal"]["type"] == "deal"


def test_three_step_deal_flow_streams_only_the_deal_card_and_history_keeps_one(
    tmp_path: Path,
) -> None:
    settings = make_settings(tmp_path)
    settings.app_path.parent.mkdir(parents=True, exist_ok=True)
    ProfileStore(settings.app_path).save(Profile(benefits_answered=True))
    app = create_app(settings, DemoChatModel(catalog=load_catalog()), "demo")
    with TestClient(app) as client:
        response = client.post(
            "/conversations/three1/messages", json={"text": "Best price for Sony WH-1000XM5"}
        )
        history = client.get("/conversations/three1").json()["messages"]
    events = parse_sse(response.text)
    assert [data["type"] for name, data in events if name == "result"] == ["deal"]
    assert [name for name, _ in events].count("status") == 1
    assert [(m["card"] or {}).get("type") for m in history if m["card"]] == ["deal"]
