"""MVP 09: the assumption level, the quick question below it, and corrections (API seam).

A fact the assistant is unsure of (its confidence is below the level's threshold) becomes one
quick question with ready choices instead of a write. The threshold per level, worked out by
hand: 1 -> 0.8, 2 -> 0.6, 3 -> 0.4, 4 -> 0.2, 5 -> 0.0 (a fact at the threshold is saved).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel, tool_call
from fastapi.testclient import TestClient

from test_api import make_settings, parse_sse, route_to

from shopperbuddy.api import create_app
from shopperbuddy.memory import MemoryStore, should_ask

T0 = datetime(2026, 11, 23, 9, 0, 0, tzinfo=UTC)
ARGS = {"scope": "category", "subject": "headphones", "text": "Wants ANC"}


def remember_args(confidence: float, **more: Any) -> dict[str, Any]:
    return {**ARGS, "confidence": confidence, **more}


def start(tmp_path: Path, script: list[Any], level: int = 3) -> TestClient:
    """An API with a scripted model, and the shopper's assumption level already set."""
    client = TestClient(create_app(make_settings(tmp_path), ScriptedChatModel(script=script), "demo"))
    client.__enter__()
    assert client.put("/profile", json={"assumption_level": level}).status_code == 200
    return client


def say(client: TestClient, text: str = "I like ANC", conversation: str = "c1") -> list[tuple[str, dict[str, Any]]]:
    return parse_sse(client.post(f"/conversations/{conversation}/messages", json={"text": text}).text)


def answer(client: TestClient, choice: str, conversation: str = "c1") -> Any:
    return client.post(f"/conversations/{conversation}/answer", json={"choice": choice})


def questions(events: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    return [data for name, data in events if name == "result" and data["type"] == "question"]


def ask_script(confidence: float) -> list[Any]:
    return [route_to("deal"), tool_call("remember", remember_args(confidence)), "noted"]


@pytest.mark.parametrize(
    ("level", "confidence", "asks"),
    [
        (1, 0.79, True), (1, 0.8, False),
        (2, 0.59, True), (2, 0.6, False),
        (3, 0.39, True), (3, 0.4, False),
        (4, 0.19, True), (4, 0.2, False),
        (5, 0.0, False), (5, 1.0, False),
        (1, 0.0, True), (3, 1.0, False),
    ],
)
def test_should_ask_below_the_threshold_of_the_level(level: int, confidence: float, asks: bool) -> None:
    assert should_ask(confidence, level) is asks


def test_a_fact_below_the_level_is_a_quick_question_and_is_not_saved(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.39))
    (card,) = questions(say(client))
    assert card["kind"] == "memory"
    assert card["assumed"] == "Wants ANC"
    assert [c["id"] for c in card["choices"]] == ["category", "profile", "skip"]
    assert client.get("/memories").json()["items"] == []


def test_a_fact_at_the_threshold_is_saved_without_a_question(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.4))
    events = say(client)
    assert questions(events) == []
    assert [i["text"] for i in client.get("/memories").json()["items"]] == ["Wants ANC"]


def test_a_higher_level_means_fewer_questions(tmp_path: Path) -> None:
    ask_at_2 = questions(say(start(tmp_path / "a", ask_script(0.5), level=2)))
    ask_at_4 = questions(say(start(tmp_path / "b", ask_script(0.5), level=4)))
    assert len(ask_at_2) == 1 and ask_at_4 == []


def test_the_lowest_confidence_is_saved_silently_at_the_top_level(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.0), level=5)
    assert questions(say(client)) == []
    assert len(client.get("/memories").json()["items"]) == 1


def test_answering_saves_at_the_chosen_scope_and_the_chat_goes_on(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3))
    say(client)
    events = parse_sse(answer(client, "profile").text)
    assert "noted" in "".join(d["text"] for n, d in events if n == "token")
    assert events[-1][0] == "done"
    (item,) = client.get("/memories").json()["items"]
    assert (item["scope"], item["subject"], item["text"]) == ("profile", "", "Wants ANC")


def test_answering_with_the_asked_scope_keeps_the_subject(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3))
    say(client)
    answer(client, "category")
    (item,) = client.get("/memories").json()["items"]
    assert (item["scope"], item["subject"]) == ("category", "headphones")


def test_answering_skip_saves_nothing(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3))
    say(client)
    assert answer(client, "skip").status_code == 200
    assert client.get("/memories").json()["items"] == []


def test_a_choice_that_was_not_offered_is_refused_and_the_question_stays(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3))
    say(client)
    assert answer(client, "product").status_code == 422
    assert client.get("/conversations/c1").json()["pending_question"]["kind"] == "memory"


def test_answering_with_no_question_open_is_a_conflict(tmp_path: Path) -> None:
    client = start(tmp_path, [route_to("deal"), "hi"])
    say(client)
    assert answer(client, "skip").status_code == 409


def test_the_open_question_shows_in_the_history_until_answered(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3))
    say(client)
    assert client.get("/conversations/c1").json()["pending_question"]["assumed"] == "Wants ANC"
    answer(client, "skip")
    assert client.get("/conversations/c1").json()["pending_question"] is None


def test_a_button_label_sent_as_a_message_answers_the_question(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3))
    (card,) = questions(say(client))
    label = next(c["label"] for c in card["choices"] if c["id"] == "profile")
    say(client, label)
    (item,) = client.get("/memories").json()["items"]
    assert item["scope"] == "profile"


def test_a_new_message_closes_the_open_question_without_saving(tmp_path: Path) -> None:
    script = [*ask_script(0.3)[:2], route_to("deal"), "hello again"]
    client = start(tmp_path, script)
    say(client)
    events = say(client, "something else")
    assert events[-1][0] == "done"
    assert client.get("/memories").json()["items"] == []
    assert client.get("/conversations/c1").json()["pending_question"] is None
    texts = [(m["role"], m["text"]) for m in client.get("/conversations/c1").json()["messages"] if m["text"]]
    assert ("assistant", "noted") not in texts  # closing the question runs no hidden model turn
    assert texts[-1] == ("assistant", "hello again")


def test_raising_the_level_while_a_question_is_open_does_not_save_after_skip(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3), level=3)
    say(client)
    assert client.put("/profile", json={"assumption_level": 5}).status_code == 200
    assert answer(client, "skip").status_code == 200
    assert client.get("/memories").json()["items"] == []


def test_raising_the_level_then_typing_does_not_save(tmp_path: Path) -> None:
    client = start(tmp_path, [*ask_script(0.3)[:2], route_to("deal"), "hi"], level=3)
    say(client)
    client.put("/profile", json={"assumption_level": 5})
    say(client, "something else")
    assert client.get("/memories").json()["items"] == []


def test_a_model_failure_after_closing_a_question_gives_an_error_event(tmp_path: Path) -> None:
    client = start(tmp_path, [*ask_script(0.3)[:2], route_to("deal")])  # no reply left for the new turn
    say(client)
    events = say(client, "something else")
    assert [n for n, _ in events][-1] == "error"
    assert client.get("/memories").json()["items"] == []


def test_an_answer_after_the_level_rose_still_saves_at_the_chosen_scope(tmp_path: Path) -> None:
    client = start(tmp_path, ask_script(0.3), level=3)
    say(client)
    client.put("/profile", json={"assumption_level": 5})
    answer(client, "profile")
    (item,) = client.get("/memories").json()["items"]
    assert item["scope"] == "profile"


@pytest.mark.parametrize(("confidence", "asks"), [(0.79, True), (0.8, False)])
def test_the_level_1_edge_at_the_api(tmp_path: Path, confidence: float, asks: bool) -> None:
    client = start(tmp_path, ask_script(confidence), level=1)
    assert bool(questions(say(client))) is asks


def test_a_correction_moves_a_memory_to_another_scope(tmp_path: Path) -> None:
    client = start(tmp_path, ["unused"])
    saved = MemoryStore(tmp_path / "data" / "app.sqlite").remember(
        "product", "Prefers blue", 0.7, T0, subject="sony-wh1000xm5"
    )
    moved = client.patch(f"/memories/{saved.id}", json={"scope": "profile"})
    assert moved.status_code == 200
    body = moved.json()
    assert (body["id"], body["scope"], body["subject"], body["text"]) == (
        saved.id, "profile", "", "Prefers blue"
    )
    (item,) = client.get("/memories").json()["items"]
    assert (item["scope"], item["subject"]) == ("profile", "")


def test_a_correction_to_a_category_needs_a_known_subject(tmp_path: Path) -> None:
    client = start(tmp_path, ["unused"])
    saved = MemoryStore(tmp_path / "data" / "app.sqlite").remember("profile", "Likes ANC", 0.7, T0)
    assert client.patch(f"/memories/{saved.id}", json={"scope": "category"}).status_code == 422
    bad = client.patch(f"/memories/{saved.id}", json={"scope": "category", "subject": "hoses"})
    assert bad.status_code == 422
    good = client.patch(f"/memories/{saved.id}", json={"scope": "category", "subject": "Headphones"})
    assert (good.json()["scope"], good.json()["subject"]) == ("category", "headphones")


def test_a_correction_that_meets_the_same_fact_merges_into_one(tmp_path: Path) -> None:
    client = start(tmp_path, ["unused"])
    store = MemoryStore(tmp_path / "data" / "app.sqlite")
    store.remember("profile", "Prefers blue", 0.4, T0)
    moving = store.remember("product", "Prefers blue", 0.9, T0, subject="sony-wh1000xm5")
    assert client.patch(f"/memories/{moving.id}", json={"scope": "profile"}).status_code == 200
    (item,) = client.get("/memories").json()["items"]
    assert (item["scope"], item["confidence"]) == ("profile", 0.9)


def test_a_correction_of_an_unknown_memory_is_404(tmp_path: Path) -> None:
    client = start(tmp_path, ["unused"])
    assert client.patch("/memories/999", json={"scope": "profile"}).status_code == 404


def test_the_shopper_corrects_a_memory_in_chat_through_the_move_tool(tmp_path: Path) -> None:
    saved = MemoryStore(tmp_path / "data" / "app.sqlite").remember(
        "product", "Prefers blue", 0.7, T0, subject="sony-wh1000xm5"
    )
    move = tool_call("move_memory", {"memory_id": saved.id, "scope": "profile"})
    client = start(tmp_path, [route_to("deal"), move, "moved"])
    say(client, "no, I prefer blue everywhere")
    (item,) = client.get("/memories").json()["items"]
    assert (item["scope"], item["subject"]) == ("profile", "")


def test_the_assumption_level_edges_through_the_profile(tmp_path: Path) -> None:
    client = start(tmp_path, ["unused"])
    for level, status in [(0, 422), (1, 200), (5, 200), (6, 422)]:
        assert client.put("/profile", json={"assumption_level": level}).status_code == status
    assert client.get("/profile").json()["assumption_level"] == 5
