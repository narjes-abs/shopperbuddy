"""The streaming HTTP API, tested through TestClient with a fake chat model."""

from __future__ import annotations

import json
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
from shopperbuddy.config import Settings

REPLY = "Hello there shopper"


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        model_name="test-model",
        model_base_url="http://localhost:0",
        system_prompt="You are a test assistant.",
        iteration_limit=5,
        threads_path=tmp_path / "data" / "threads.sqlite",
        app_path=tmp_path / "data" / "app.sqlite",
        model_api_key=None,
    )


def fake_model(reply: str = REPLY) -> ScriptedChatModel:
    return ScriptedChatModel(script=[reply])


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
    assert events[-1] == ("done", {"conversation_id": "c1", "model": "demo"})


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
            {"role": "shopper", "text": "hi", "card": None},
            {"role": "assistant", "text": REPLY, "card": None},
        ],
    }
    assert unknown.status_code == 200
    assert unknown.json() == {"conversation_id": "nobody", "messages": []}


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
    assert response.json() == {"status": "ok", "model": "demo"}


def test_deal_search_turn_emits_one_status_before_the_first_result(tmp_path: Path) -> None:
    script: list[str | AIMessage] = [tool_call("deal_search", {"product": "Sony WH-1000XM5"}), "Here you go"]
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
    script: list[str | AIMessage] = [tool_call("deal_search", {"product": "Zorblax 9000"}), "Not found"]
    app = create_app(make_settings(tmp_path), ScriptedChatModel(script=script), "demo")
    with TestClient(app) as client:
        response = client.post("/conversations/n1/messages", json={"text": "zorblax?"})
        history = client.get("/conversations/n1").json()
    results = [data for name, data in parse_sse(response.text) if name == "result"]
    assert [r["type"] for r in results] == ["none"]
    assert all((m["card"] or {}).get("type") != "none" for m in history["messages"])
