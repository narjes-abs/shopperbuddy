"""The per-turn budget and the progress stream (`?progress=true`), with fake models and the sample catalog."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel, tool_call
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGenerationChunk
from test_api import make_settings, parse_sse, route_to
from test_assumption import ask_script, start

from shopperbuddy.api import create_app
from shopperbuddy.budget import WRAP_UP_TEXT, TurnBudget, TurnSpend, trim_for_model
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.config import load_settings
from shopperbuddy.stream_events import FinalEvent

SONY = "Best price for Sony WH-1000XM5"
NEED = "Headphones for flights under €300"
Events = list[tuple[str, Any]]


def demo_app(tmp_path: Path, budget: TurnBudget | None = None) -> Any:
    settings = make_settings(tmp_path)
    if budget is not None:
        settings = replace(settings, budget=budget)
    return create_app(settings, DemoChatModel(catalog=load_catalog()), "demo")


def post(client: TestClient, text: str, progress: bool, conversation_id: str = "c1") -> Events:
    query = "?progress=true" if progress else ""
    return parse_sse(client.post(f"/conversations/{conversation_id}/messages{query}", json={"text": text}).text)


def names(events: Events) -> list[str]:
    return [name for name, _ in events]


def final_of(events: Events) -> dict[str, Any]:
    assert names(events)[-1] == "final"
    final: dict[str, Any] = events[-1][1]
    return final


def no_question_profile(client: TestClient) -> None:
    client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})


# The progress stream and the plain stream describe the same turn.


@pytest.mark.parametrize("text, answered", [(SONY, True), (SONY, False), (NEED, True)])
def test_final_equals_the_plain_stream_for_the_same_turn(tmp_path: Path, text: str, answered: bool) -> None:
    with TestClient(demo_app(tmp_path / "plain")) as client:
        if answered:
            no_question_profile(client)
        plain = post(client, text, progress=False)
    with TestClient(demo_app(tmp_path / "progress")) as client:
        if answered:
            no_question_profile(client)
        progress = post(client, text, progress=True)
    final = final_of(progress)
    assert final["cards"] == [data for name, data in plain if name == "result"]
    assert final["text"] == "".join(data["text"] for name, data in plain if name == "token")
    assert final["card"] == final["cards"][-1]
    assert final["more_available"] is False
    FinalEvent.model_validate(final)


def test_events_arrive_in_order_status_then_partial_then_text_then_final(tmp_path: Path) -> None:
    with TestClient(demo_app(tmp_path)) as client:
        no_question_profile(client)
        events = post(client, SONY, progress=True)
    order = names(events)
    assert order[0] == "status"
    assert "budget_hit" not in order and "error" not in order
    assert order.index("partial_result") < order.index("token") < order.index("final")
    assert order.count("final") == 1
    rounds = [data for name, data in events if name == "status"]
    assert all(0 <= s["done"] <= s["total"] for s in rounds)
    assert any(s["done"] == s["total"] for s in rounds)
    assert rounds[0]["done"] == 0 and rounds[0]["label"]
    deal = [data["card"] for name, data in events if name == "partial_result"][-1]
    assert deal["type"] == "deal" and deal["best"]["total_cost"] == "268.99"  # priced in code


def test_a_turn_paused_on_the_question_ends_with_the_question_card(tmp_path: Path) -> None:
    with TestClient(demo_app(tmp_path)) as client:
        events = post(client, SONY, progress=True)
    assert final_of(events)["card"]["type"] == "question"
    assert [d["card"]["type"] for n, d in events if n == "partial_result"][-1] == "question"


def test_the_answer_route_has_a_progress_stream_too(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3))
    asked = parse_sse(client.post("/conversations/c1/messages?progress=true", json={"text": "I like ANC"}).text)
    assert final_of(asked)["card"]["type"] == "question"
    events = parse_sse(client.post("/conversations/c1/answer?progress=true", json={"choice": "profile"}).text)
    client.__exit__(None, None, None)
    assert "noted" in final_of(events)["text"]


def test_the_shipped_budget_lets_a_full_deal_turn_finish(tmp_path: Path) -> None:
    shipped = load_settings(Path("config/shopperbuddy.toml"), env={}).budget
    with TestClient(demo_app(tmp_path, shipped)) as client:
        no_question_profile(client)
        events = post(client, SONY, progress=True)
    assert final_of(events)["more_available"] is False
    assert final_of(events)["card"]["type"] == "deal"


# A budget hit ends the turn with what it has, never an error.


def test_tool_call_budget_ends_the_turn_in_code_with_more_available(tmp_path: Path) -> None:
    model = ScriptedChatModel(
        script=[
            route_to("deal"),
            tool_call("get_product", {"query": "Sony"}, "a"),
            tool_call("get_product", {"query": "Sony"}, "b"),
            tool_call("get_product", {"query": "Sony"}, "c"),
            "never reached",
        ]
    )
    settings = replace(make_settings(tmp_path), budget=TurnBudget(max_tool_calls=2))
    with TestClient(create_app(settings, model, "demo")) as client:
        events = post(client, "Sony WH-1000XM5", progress=True)
    assert "error" not in names(events)
    assert names(events)[-2:] == ["budget_hit", "final"]
    assert events[-2][1]["limit"] == "tool_calls"
    final = final_of(events)
    assert final["more_available"] is True and final["text"] == WRAP_UP_TEXT
    assert model.cursor == 4  # no model call after the budget ran out


def test_a_parallel_batch_over_budget_answers_every_call_and_the_thread_stays_usable(tmp_path: Path) -> None:
    three = AIMessage(
        content="",
        tool_calls=[{"name": "get_product", "args": {"query": "Sony"}, "id": f"p{i}"} for i in range(3)],
    )
    model = ScriptedChatModel(script=[route_to("deal"), three, route_to("unclear"), "Which product?"])
    settings = replace(make_settings(tmp_path), budget=TurnBudget(max_tool_calls=2))
    with TestClient(create_app(settings, model, "demo")) as client:
        first = post(client, "Sony WH-1000XM5", progress=False)
        second = post(client, "hm", progress=False)
    assert names(first)[-1] == "done" and "error" not in names(first)
    assert "".join(d["text"] for n, d in first if n == "token") == WRAP_UP_TEXT
    assert "".join(d["text"] for n, d in second if n == "token") == "Which product?"


class SlowModel(ScriptedChatModel):
    """Routes at once, then takes far longer than the turn may run."""

    async def _astream(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> AsyncIterator[ChatGenerationChunk]:
        if self.cursor > 0:
            await asyncio.sleep(5)
        for chunk in self._stream(messages, stop, None, **kwargs):
            yield chunk

    async def _agenerate(self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        return self._generate(messages, stop, None, **kwargs)


def test_turn_timeout_ends_with_budget_hit_and_a_saved_wrap_up(tmp_path: Path) -> None:
    model = SlowModel(script=[route_to("deal"), "too late"])
    settings = replace(make_settings(tmp_path), budget=TurnBudget(turn_timeout_s=0.2))
    with TestClient(create_app(settings, model, "demo")) as client:
        events = post(client, "Sony WH-1000XM5", progress=True)
        history = client.get("/conversations/c1").json()["messages"]
    assert names(events)[-2:] == ["budget_hit", "final"]
    assert events[-2][1]["limit"] == "timeout"
    assert final_of(events)["more_available"] is True
    assert history[-1]["text"] == WRAP_UP_TEXT


def test_step_limit_on_the_progress_stream_is_a_budget_hit(tmp_path: Path) -> None:
    calls = [tool_call("get_product", {"query": "Sony"}, f"s{i}") for i in range(10)]
    model = ScriptedChatModel(script=[route_to("deal"), *calls])
    settings = replace(make_settings(tmp_path), iteration_limit=4)
    with TestClient(create_app(settings, model, "demo")) as client:
        events = post(client, "Sony WH-1000XM5", progress=True)
    assert names(events)[-2:] == ["budget_hit", "final"]
    assert events[-2][1]["limit"] == "steps"


# The model's view of a tool result, and the counters.


def test_trim_keeps_json_cuts_lists_and_marks_more_available() -> None:
    card = {"type": "compare", "items": [{"name": f"p{i}", "price": "10.00"} for i in range(30)]}
    trimmed = json.loads(trim_for_model(json.dumps(card), TurnBudget(max_candidates=5)))
    assert trimmed["type"] == "compare" and len(trimmed["items"]) == 5 and trimmed["more_available"] is True


def test_trim_fits_the_token_cap_and_leaves_small_results_byte_identical() -> None:
    card = {"type": "compare", "items": [{"name": "x" * 200} for _ in range(10)]}
    budget = TurnBudget(max_tool_tokens=150)
    trimmed = trim_for_model(json.dumps(card), budget)
    assert len(trimmed) <= 150 * 4 and json.loads(trimmed)["more_available"] is True
    small = '{"type": "product",  "id": "a"}'
    assert trim_for_model(small, budget) == small
    assert trim_for_model("plain " * 500, budget) == ("plain " * 500)[: 150 * 4]


def test_spend_counts_tool_calls_and_fetches_and_names_the_first_limit() -> None:
    spend = TurnSpend(TurnBudget(max_tool_calls=1, max_fetches=1))
    assert spend.take_fetch() and not spend.take_fetch()
    assert spend.take_tool_call() and not spend.take_tool_call()
    assert spend.hit == "fetches"


def test_budget_config_has_defaults_and_rejects_bad_values(tmp_path: Path) -> None:
    shipped = Path("config/shopperbuddy.toml")
    assert load_settings(shipped, env={}).budget == TurnBudget()
    without = re.sub(r"\[budget\]\n(?:[^\n\[]*\n)*", "", shipped.read_text())
    for bad in ("max_tool_calls = 0", "max_tool_calls = 1.5", "turn_timeout_s = true", "max_coffee = 3"):
        path = tmp_path / "bad.toml"
        path.write_text(f"{without}\n[budget]\n{bad}\n")
        with pytest.raises(ValueError, match=r"\[budget\]"):
            load_settings(path, env={})


def test_trimming_cuts_record_lists_but_never_a_cards_metric_names() -> None:
    metrics = ["noise cancelling", "battery life", "comfort"]
    card = {"type": "compare", "metrics": metrics, "items": [{"name": f"p{i}", "pad": "x" * 400} for i in range(8)]}
    trimmed = json.loads(trim_for_model(json.dumps(card), TurnBudget(max_candidates=10, max_tool_tokens=300)))
    assert trimmed["metrics"] == metrics
    assert len(trimmed["items"]) < 8 and trimmed["more_available"] is True
