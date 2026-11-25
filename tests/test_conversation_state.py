"""The conversation state: follow-ups keep the active goal, a cut-off turn resumes, every turn
has a typed outcome (the field the client's mascot reads)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel, tool_call
from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.outputs import ChatGenerationChunk
from test_api import make_settings, parse_sse, route_to

from shopperbuddy.agent import RESUME_NOTE, conversation_notes
from shopperbuddy.api import INTERRUPTED_MESSAGE, create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel

SONY = "Best price for Sony WH-1000XM5"
FOLLOW_UPS = ["did u find anything?", "any cheaper?", "and the black one?", "yes", "still there?"]


def demo(tmp_path: Path) -> TestClient:
    return TestClient(create_app(make_settings(tmp_path), DemoChatModel(catalog=load_catalog()), "demo"))


def post(client: TestClient, text: str, conversation_id: str = "c1", progress: bool = False) -> list[tuple[str, Any]]:
    query = "?progress=true" if progress else ""
    return parse_sse(client.post(f"/conversations/{conversation_id}/messages{query}", json={"text": text}).text)


def outcome_of(events: list[tuple[str, Any]]) -> str:
    name, data = events[-1]
    assert name in {"done", "final"}
    return str(data["outcome"])


def state(client: TestClient, conversation_id: str = "c1") -> dict[str, Any]:
    graph = client.app.state.graph  # type: ignore[attr-defined]
    snapshot = client.portal.call(graph.aget_state, {"configurable": {"thread_id": conversation_id}})  # type: ignore[union-attr]
    return dict(snapshot.values)


@pytest.mark.parametrize("text", FOLLOW_UPS)
def test_a_follow_up_keeps_the_active_deal_goal(tmp_path: Path, text: str) -> None:
    with demo(tmp_path) as client:
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        assert outcome_of(post(client, SONY)) == "found"
        events = post(client, text)
        after = state(client)
    assert after["goal"] == "deal" and after["turn"] == "done"
    assert after["subject"] == "Sony WH-1000XM5"
    assert outcome_of(events) == "found"  # the follow-up searched nothing new: the result stands


def test_a_model_router_that_finds_a_follow_up_unclear_keeps_the_goal_too(tmp_path: Path) -> None:
    model = ScriptedChatModel(
        script=[
            route_to("deal"),
            tool_call("deal_search", {"product": "Sony WH-1000XM5"}),
            "Here it is.",
            route_to("unclear"),
            "Still the best.",
        ]
    )
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        post(client, SONY)
        post(client, "still there?")
        assert state(client)["goal"] == "deal"


def test_the_router_is_told_the_active_goal_and_subject() -> None:
    (note,) = conversation_notes({"messages": [], "goal": "deal", "subject": "Sony WH-1000XM5"})  # type: ignore[typeddict-item]
    assert "'deal'" in str(note.content) and "Sony WH-1000XM5" in str(note.content)
    assert conversation_notes({"messages": [], "goal": "unclear"}) == []  # type: ignore[typeddict-item]


class Recording(ScriptedChatModel):
    seen: list[str] = []

    def _stream(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Iterator[ChatGenerationChunk]:
        self.seen.extend(str(m.content) for m in messages)
        yield from super()._stream(messages, *args, **kwargs)


def test_a_turn_cut_off_by_a_stop_shows_interrupted_and_the_next_message_resumes_it(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    with demo(tmp_path) as before_stop:
        # What a stop leaves: the router ran (goal set, turn running), the assistant never did.
        graph = before_stop.app.state.graph  # type: ignore[attr-defined]
        config = {"configurable": {"thread_id": "c1"}}
        update = {"messages": [HumanMessage(SONY)], "goal": "deal", "turn": "running"}
        before_stop.portal.call(lambda: graph.aupdate_state(config, update, as_node="router"))  # type: ignore[union-attr]
    model = Recording(
        script=[route_to("unclear"), tool_call("deal_search", {"product": "Sony WH-1000XM5"}), "Found it."]
    )
    with TestClient(create_app(settings, model, "demo")) as after_restart:
        after_restart.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        lost = after_restart.get("/conversations/c1").json()
        events = post(after_restart, "did u find anything?")
        resumed = after_restart.get("/conversations/c1").json()
    assert lost["outcome"] == "interrupted"
    assert lost["messages"][-1] == {"role": "assistant", "text": INTERRUPTED_MESSAGE, "card": None, "advice": False}
    assert outcome_of(events) == "found"
    assert any(n == "result" and d["type"] == "deal" for n, d in events)
    assert RESUME_NOTE in model.seen
    assert resumed["outcome"] == "found"
    assert INTERRUPTED_MESSAGE not in [m["text"] for m in resumed["messages"]]


# Every path ends with an outcome, on both streams and in history.


def test_outcome_found_question_and_clarify_with_the_demo(tmp_path: Path) -> None:
    with demo(tmp_path) as client:
        assert outcome_of(post(client, "hi", "a")) == "clarify"
        assert outcome_of(post(client, SONY, "b", progress=True)) == "question"
        assert client.get("/conversations/b").json()["outcome"] == "question"
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        assert outcome_of(post(client, SONY, "c", progress=True)) == "found"
        assert client.get("/conversations/c").json()["outcome"] == "found"


def test_outcome_none_when_the_search_finds_nothing(tmp_path: Path) -> None:
    model = ScriptedChatModel(
        script=[
            route_to("deal"),
            tool_call("deal_search", {"product": "Zorblax 9000"}),
            "Not in the catalog.",
            "General advice: check the maker's site.",
        ]
    )
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        events = post(client, "Best price for Zorblax 9000")
        assert outcome_of(events) == "none"
        assert client.get("/conversations/c1").json()["outcome"] == "none"


class Broken(ScriptedChatModel):
    def _stream(self, *args: Any, **kwargs: Any) -> Iterator[ChatGenerationChunk]:
        if self.cursor > 0:
            raise RuntimeError("provider down")
        yield from super()._stream(*args, **kwargs)


def test_outcome_failed_when_the_model_fails_and_the_next_turn_is_not_taken_for_interrupted(tmp_path: Path) -> None:
    with TestClient(create_app(make_settings(tmp_path), Broken(script=[route_to("deal"), "x"]), "demo")) as client:
        events = post(client, SONY)
        history = client.get("/conversations/c1").json()
    assert events[-1][0] == "error"
    assert history["outcome"] == "failed"
    assert INTERRUPTED_MESSAGE not in [m["text"] for m in history["messages"]]
