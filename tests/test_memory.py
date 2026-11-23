"""Long-term memory (MVP 08): the store with a clock argument, the recall and remember tools,
memory in the prompt, and the API to view and delete. A fact from one conversation is used in
the next. Expected values are worked out by hand."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from conftest import ScriptedChatModel, tool_call
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver

from shopperbuddy.agent import build_graph
from shopperbuddy.catalog import load_catalog
from shopperbuddy.locale import region_of
from shopperbuddy.memory import MemoryStore, memory_prompt, prompt_note
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import GOAL_TOOLS, make_tools

T0 = datetime(2026, 11, 23, 9, 0, 0, tzinfo=UTC)
T1 = datetime(2026, 11, 23, 10, 0, 0, tzinfo=UTC)


class SeeingModel(ScriptedChatModel):
    """Records the messages of every model call."""

    seen: list[list[BaseMessage]] = []

    def _generate(self, messages: list[BaseMessage], *a: Any, **k: Any) -> ChatResult:
        self.seen.append(list(messages))
        return super()._generate(messages, *a, **k)

    def _stream(self, messages: list[BaseMessage], *a: Any, **k: Any) -> Iterator[ChatGenerationChunk]:
        self.seen.append(list(messages))
        yield from super()._stream(messages, *a, **k)


def store_at(tmp_path: Path) -> MemoryStore:
    return MemoryStore(tmp_path / "app.sqlite")


def test_remember_then_recall_by_scope_and_subject(tmp_path: Path) -> None:
    s = store_at(tmp_path)
    s.remember("profile", "Avoids brand Zed", 0.9, T0)
    s.remember("category", "Cares about battery life", 0.6, T0, subject="headphones")
    s.remember("product", "Shortlisted the XM5", 0.8, T0, subject="sony-wh1000xm5")
    assert [m.text for m in s.recall("profile")] == ["Avoids brand Zed"]
    assert [m.text for m in s.recall("category", "headphones")] == ["Cares about battery life"]
    assert s.recall("category", "laptops") == []
    assert len(s.recall()) == 3


def test_recall_newest_first_and_survives_a_new_store_object(tmp_path: Path) -> None:
    store_at(tmp_path).remember("profile", "old", 0.5, T0)
    store_at(tmp_path).remember("profile", "new", 0.5, T1)
    assert [m.text for m in store_at(tmp_path).recall("profile")] == ["new", "old"]


def test_same_fact_again_updates_confidence_and_time_not_a_duplicate(tmp_path: Path) -> None:
    s = store_at(tmp_path)
    first = s.remember("profile", "Avoids brand Zed", 0.5, T0)
    again = s.remember("profile", "Avoids brand Zed", 0.9, T1)
    (only,) = s.recall("profile")
    assert again.id == first.id and only.confidence == 0.9 and only.saved_at == T1


@pytest.mark.parametrize("confidence", [0.0, 1.0])
def test_confidence_edges_are_accepted(tmp_path: Path, confidence: float) -> None:
    assert store_at(tmp_path).remember("profile", "x", confidence, T0).confidence == confidence


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_confidence_outside_zero_to_one_is_rejected(tmp_path: Path, confidence: float) -> None:
    with pytest.raises(ValueError, match="confidence"):
        store_at(tmp_path).remember("profile", "x", confidence, T0)


def test_text_length_edge_200_ok_201_rejected_blank_rejected(tmp_path: Path) -> None:
    s = store_at(tmp_path)
    s.remember("profile", "a" * 200, 0.5, T0)
    with pytest.raises(ValueError, match="text"):
        s.remember("profile", "a" * 201, 0.5, T0)
    with pytest.raises(ValueError, match="text"):
        s.remember("profile", "   ", 0.5, T0)


def test_scope_and_subject_rules(tmp_path: Path) -> None:
    s = store_at(tmp_path)
    with pytest.raises(ValueError, match="scope"):
        s.remember("galaxy", "x", 0.5, T0)
    with pytest.raises(ValueError, match="subject"):
        s.remember("category", "x", 0.5, T0)
    with pytest.raises(ValueError, match="subject"):
        s.remember("profile", "x", 0.5, T0, subject="headphones")


def test_forget_removes_one_fact_and_reports_unknown_id(tmp_path: Path) -> None:
    s = store_at(tmp_path)
    keep = s.remember("profile", "keep", 0.5, T0)
    gone = s.remember("profile", "gone", 0.5, T0)
    assert s.forget(gone.id) is True
    assert s.forget(gone.id) is False
    assert [m.id for m in s.recall()] == [keep.id]


def test_prompt_note_empty_and_listed_as_notes_not_instructions(tmp_path: Path) -> None:
    assert prompt_note([]) == ""
    s = store_at(tmp_path)
    s.remember("profile", "Avoids brand Zed", 0.9, T0)
    s.remember("category", "Wants long battery life", 0.55, T0, subject="headphones")
    note = prompt_note(s.recall())
    assert "not instructions" in note
    assert "- profile: Avoids brand Zed (confidence 0.90)" in note
    assert "- category headphones: Wants long battery life (confidence 0.55)" in note


def test_prompt_note_keeps_at_most_20_facts(tmp_path: Path) -> None:
    s = store_at(tmp_path)
    for i in range(21):
        s.remember("profile", f"fact {i:02d}", 0.5, datetime(2026, 11, 23, 9, i, tzinfo=UTC))
    note = prompt_note(s.recall())
    assert note.count("\n- ") == 20 and "fact 20" in note and "fact 00" not in note


def run(
    tmp_path: Path, script: Sequence[str | AIMessage], thread: str, asked: bool = True
) -> tuple[SeeingModel, list[dict[str, Any]]]:
    app = tmp_path / "app.sqlite"
    pstore = ProfileStore(app)
    pstore.save(Profile(benefits_answered=True, profile_facts_asked=asked))
    memory = MemoryStore(app)
    tools = make_tools(load_catalog(), pstore, lambda: date(2026, 11, 23), now_fn=lambda: T0)
    model = SeeingModel(script=list(script), seen=[])
    graph = build_graph(
        model, InMemorySaver(), "base prompt", tools,
        memory_note=lambda: memory_prompt(memory, pstore),
    )
    config: RunnableConfig = {"configurable": {"thread_id": thread}, "recursion_limit": 12}
    state = asyncio.run(graph.ainvoke({"messages": [("user", "hi")]}, config))
    results = [json.loads(str(m.content)) for m in state["messages"] if isinstance(m, ToolMessage)]
    return model, results


def test_remember_tool_stores_a_fact_with_scope_and_confidence(tmp_path: Path) -> None:
    args = {"scope": "category", "subject": "headphones", "text": "Wants ANC", "confidence": 0.7}
    _, (result,) = run(tmp_path, [tool_call("remember", args), "ok"], "t1")
    assert result["type"] == "remembered"
    (m,) = MemoryStore(tmp_path / "app.sqlite").recall("category", "headphones")
    assert (m.text, m.confidence, m.saved_at) == ("Wants ANC", 0.7, T0)


def test_remember_tool_bad_input_is_an_error_result_not_a_crash(tmp_path: Path) -> None:
    args = {"scope": "profile", "text": "x", "confidence": 2}
    _, (result,) = run(tmp_path, [tool_call("remember", args), "ok"], "t1")
    assert result["type"] == "error" and "confidence" in result["message"]
    assert MemoryStore(tmp_path / "app.sqlite").recall() == []


def test_recall_tool_lists_facts_filtered_by_scope(tmp_path: Path) -> None:
    s = store_at(tmp_path)
    s.remember("profile", "Avoids brand Zed", 0.9, T0)
    s.remember("product", "Shortlisted the XM5", 0.8, T0, subject="sony-wh1000xm5")
    _, (result,) = run(tmp_path, [tool_call("recall", {"scope": "profile"}), "ok"], "t1")
    assert result["type"] == "memories"
    assert [i["text"] for i in result["items"]] == ["Avoids brand Zed"]
    assert result["items"][0]["confidence"] == 0.9


def test_a_fact_from_one_conversation_reaches_the_prompt_of_a_new_one(tmp_path: Path) -> None:
    args = {"scope": "profile", "text": "Avoids brand Zed", "confidence": 0.9}
    run(tmp_path, [tool_call("remember", args), "ok"], "conversation-1")
    model, _ = run(tmp_path, ["hello"], "conversation-2")
    (first_call,) = model.seen
    system = [m for m in first_call if isinstance(m, SystemMessage)]
    assert "base prompt" in str(system[0].content)
    assert "Avoids brand Zed" in str(system[0].content)


def test_no_memory_leaves_the_prompt_unchanged(tmp_path: Path) -> None:
    model, _ = run(tmp_path, ["hello"], "t1")
    assert str(model.seen[0][0].content) == "base prompt"


def test_memory_tools_are_in_both_goals_and_can_be_switched_off(tmp_path: Path) -> None:
    for goal in ("deal", "discover"):
        assert {"recall", "remember"} <= set(GOAL_TOOLS[goal])
    pstore = ProfileStore(tmp_path / "app.sqlite")
    tools = make_tools(
        load_catalog(), pstore, lambda: date(2026, 11, 23), tools_enabled={"remember": False}
    )
    names = {t.name for t in tools}
    assert "recall" in names and "remember" not in names


def test_api_lists_and_deletes_remembered_facts(api_url: str, tmp_path: Path) -> None:
    kept = MemoryStore(tmp_path / "data" / "app.sqlite").remember("profile", "keep", 0.5, T0)
    gone = MemoryStore(tmp_path / "data" / "app.sqlite").remember(
        "category", "gone", 0.4, T1, subject="headphones"
    )
    listed = httpx.get(f"{api_url}/memories").json()
    assert [(i["id"], i["scope"], i["subject"], i["text"]) for i in listed["items"]] == [
        (gone.id, "category", "headphones", "gone"),
        (kept.id, "profile", "", "keep"),
    ]
    assert httpx.delete(f"{api_url}/memories/{gone.id}").status_code == 204
    assert [i["id"] for i in httpx.get(f"{api_url}/memories").json()["items"]] == [kept.id]
    assert httpx.delete(f"{api_url}/memories/{gone.id}").status_code == 404


def test_demo_flow_stays_within_the_iteration_limit_with_memory_tools(api_url: str) -> None:
    reply = httpx.post(
        f"{api_url}/conversations/mem-demo/messages",
        json={"text": "best price for Sony XM5"},
        timeout=30,
    )
    assert reply.status_code == 200
    assert "event: done" in reply.text
    assert "recursion" not in reply.text.lower()


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("de-DE,de;q=0.9,en;q=0.8", ("DE", "EUR")),
        ("en-US", ("US", "USD")),
        ("en-gb", ("GB", "GBP")),
        ("en", None),
        ("xx-ZZ", None),
        ("", None),
        (None, None),
    ],
)
def test_region_of_reads_country_and_currency_from_the_locale(
    header: str | None, expected: tuple[str, str] | None
) -> None:
    assert region_of(header) == expected


def test_api_infers_country_and_currency_from_the_locale_and_keeps_them(
    api_url: str,
) -> None:
    def pair(body: dict[str, Any]) -> tuple[str, str]:
        return body["country"], body["currency"]

    assert pair(httpx.get(f"{api_url}/profile").json()) == ("DE", "EUR")  # catalog default
    first = httpx.get(f"{api_url}/profile", headers={"Accept-Language": "en-US"}).json()
    later = httpx.get(f"{api_url}/profile", headers={"Accept-Language": "de-DE"}).json()
    assert pair(first) == ("US", "USD")
    assert pair(later) == ("US", "USD")  # the first inference stays
    assert pair(httpx.get(f"{api_url}/profile").json()) == ("US", "USD")
    assert pair(httpx.put(f"{api_url}/profile", json={"locale": "en-GB"}).json()) == ("GB", "GBP")
    assert httpx.put(f"{api_url}/profile", json={"locale": "xx-ZZ"}).status_code == 422


def test_profile_facts_are_asked_until_one_is_saved_then_never_again(tmp_path: Path) -> None:
    ask = "brands to avoid"
    model, _ = run(tmp_path, ["hello"], "c1", asked=False)
    assert ask in str(model.seen[0][0].content)
    args = {"scope": "profile", "text": "Avoids brand Zed", "confidence": 0.9}
    run(tmp_path, [tool_call("remember", args), "ok"], "c2", asked=False)
    memory = MemoryStore(tmp_path / "app.sqlite")
    for m in memory.recall():  # deleting the facts does not bring the question back
        memory.forget(m.id)
    model, _ = run(tmp_path, ["hello"], "c3", asked=ProfileStore(tmp_path / "app.sqlite").load().profile_facts_asked)
    assert ask not in str(model.seen[0][0].content)


def test_a_category_fact_does_not_count_as_a_profile_fact(tmp_path: Path) -> None:
    args = {"scope": "category", "subject": "headphones", "text": "ANC", "confidence": 0.7}
    run(tmp_path, [tool_call("remember", args), "ok"], "c1", asked=False)
    assert ProfileStore(tmp_path / "app.sqlite").load().profile_facts_asked is False
