"""The agent edits Settings through `update_setting`: applied only on a quote, else suggested."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from conftest import ScriptedChatModel, tool_call
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from test_api import make_settings, parse_sse, route_to

from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.profile import ProfileStore
from shopperbuddy.settings_registry import SettingsEditor, SettingsStore
from shopperbuddy.tools import GOAL_TOOLS, TOOL_NAMES

SAID = "I bank with Revolut"
Events = list[tuple[str, Any]]


def update(args: dict[str, Any]) -> Any:
    base = {"key": "bank_providers", "op": "add", "value": "Revolut", "mode": "apply",
            "reason": "You said so.", "quote": "bank with Revolut"}
    return tool_call("update_setting", {**base, **args})


@contextmanager
def session(
    tmp_path: Path, call: Any, text: str = SAID, progress: bool = False
) -> Iterator[tuple[TestClient, Events]]:
    """An app whose scripted model makes one `update_setting` call; yields the client and the turn's events."""
    model = ScriptedChatModel(script=[route_to("deal"), call, "Noted."])
    with TestClient(create_app(make_settings(tmp_path), model, "demo")) as client:
        query = "?progress=true" if progress else ""
        yield client, parse_sse(client.post(f"/conversations/c1/messages{query}", json={"text": text}).text)


def banks(client: TestClient) -> list[str]:
    banks_: list[str] = client.get("/profile").json()["bank_providers"]
    return banks_


def pending(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/settings/suggestions").json()["suggestions"]
    return found


def test_the_tool_is_offered_for_both_goals_and_switchable() -> None:
    assert all("update_setting" in names for names in GOAL_TOOLS.values())
    assert "update_setting" in TOOL_NAMES


def test_a_plain_statement_with_its_quote_is_applied(tmp_path: Path) -> None:
    with session(tmp_path, update({})) as (client, _):
        assert banks(client) == ["Revolut"]
        item = next(i for i in client.get("/settings").json()["items"] if i["key"] == "bank_providers")
        assert item["source"] == "agent" and item["updated_at"]
        assert pending(client) == []


def test_the_quote_is_matched_ignoring_case_and_spacing(tmp_path: Path) -> None:
    with session(tmp_path, update({"quote": "BANK  with\nrevolut"})) as (client, _):
        assert banks(client) == ["Revolut"]


def test_a_vague_hint_becomes_a_suggestion_that_can_be_accepted(tmp_path: Path) -> None:
    call = update({"quote": "I use Revolut every day"})
    with session(tmp_path, call, "my money is at that blue card app") as (client, _):
        assert banks(client) == []
        [found] = pending(client)
        assert (found["key"], found["op"], found["value"]) == ("bank_providers", "add", "Revolut")
        accepted = client.post(f"/settings/suggestions/{found['id']}/accept")
        assert accepted.json()["type"] == "setting_changed"
        assert banks(client) == ["Revolut"] and pending(client) == []
        assert client.post(f"/settings/suggestions/{found['id']}/accept").status_code == 404


def test_a_dismissed_suggestion_is_gone_and_wrote_nothing(tmp_path: Path) -> None:
    with session(tmp_path, update({"mode": "suggest", "quote": ""})) as (client, _):
        [found] = pending(client)
        assert banks(client) == []
        assert client.post(f"/settings/suggestions/{found['id']}/dismiss").status_code == 204
        assert pending(client) == [] and banks(client) == []
        assert client.post(f"/settings/suggestions/{found['id']}/dismiss").status_code == 404


def test_a_short_quote_does_not_count(tmp_path: Path) -> None:
    with session(tmp_path, update({"quote": "I"})) as (client, _):
        assert banks(client) == [] and len(pending(client)) == 1


def test_unknown_key_or_bad_value_is_rejected_and_nothing_is_written(tmp_path: Path) -> None:
    bad: tuple[dict[str, Any], ...] = (
        {"key": "password"},
        {"key": "assumption_level", "op": "set", "value": 9},
        {"key": "held_benefit_ids", "value": "payback"},
        {"key": "bank_providers", "op": "remove", "value": "Nobody"},
        {"key": "display_name", "op": "add", "value": "Al"},
        {"op": "frobnicate"},
    )
    for number, args in enumerate(bad):
        with session(tmp_path / str(number), update(args)) as (client, events):
            profile = client.get("/profile").json()
            assert profile["bank_providers"] == [] and profile["assumption_level"] == 3
            assert profile["held_benefit_ids"] == [] and profile["display_name"] is None
            assert pending(client) == [] and events[-1][0] == "done"


def test_the_model_reads_a_tool_invalid_note_for_a_bad_key(tmp_path: Path) -> None:
    with session(tmp_path, update({"key": "password"})) as (client, _):
        config = {"configurable": {"thread_id": "c1"}}
        messages = client.app.state.graph.get_state(config).values["messages"]  # type: ignore[attr-defined]
    note = json.loads(next(m for m in messages if m.type == "tool").content)
    assert note["type"] == "tool_invalid" and "bank_providers" in note["message"]


def test_undo_restores_the_previous_value(tmp_path: Path) -> None:
    call = update({"key": "assumption_level", "op": "set", "value": 5})
    with session(tmp_path, call, progress=True) as (client, events):
        assert client.get("/profile").json()["assumption_level"] == 5
        change = next(d for n, d in events if n == "setting_changed")
        assert client.post(f"/settings/changes/{change['id']}/undo").json()["assumption_level"] == 3
        assert client.post(f"/settings/changes/{change['id']}/undo").status_code == 409
        assert client.post("/settings/changes/999/undo").status_code == 404


def test_undo_also_restores_what_the_change_marked(tmp_path: Path) -> None:
    call = update({"key": "held_benefit_ids", "value": "soundshop-student"})
    with session(tmp_path, call, progress=True) as (client, events):
        profile = client.get("/profile").json()
        assert profile["held_benefit_ids"] == ["soundshop-student"] and profile["benefits_answered"] is True
        change = next(d for n, d in events if n == "setting_changed")
        profile = client.post(f"/settings/changes/{change['id']}/undo").json()
        assert profile["held_benefit_ids"] == [] and profile["benefits_answered"] is False


def test_a_user_write_sets_the_source_to_user_and_is_checked(tmp_path: Path) -> None:
    with session(tmp_path, update({})) as (client, _):
        assert client.put("/profile", json={"bank_providers": ["Other Bank"]}).json()["bank_providers"] == ["Other Bank"]
        item = next(i for i in client.get("/settings").json()["items"] if i["key"] == "bank_providers")
        assert item["source"] == "user"
        assert client.put("/profile", json={"contracts": ["x" * 80]}).status_code == 422


def test_memberships_are_kept_even_when_no_benefit_matches_them(tmp_path: Path) -> None:
    with session(tmp_path, update({})) as (client, _):
        assert client.put("/profile", json={"memberships": ["Revolut Metal"]}).json()["memberships"] == ["Revolut Metal"]
        assert client.get("/profile").json()["memberships"] == ["Revolut Metal"]


def test_the_progress_stream_carries_setting_events(tmp_path: Path) -> None:
    with session(tmp_path, update({}), progress=True) as (_, events):
        changed = [d for n, d in events if n == "setting_changed"]
        assert len(changed) == 1
        assert (changed[0]["key"], changed[0]["op"], changed[0]["value"]) == ("bank_providers", "add", "Revolut")
        assert {"id", "reason", "label"} <= set(changed[0])
        names = [n for n, _ in events]
        assert names.index("setting_changed") < names.index("final")
        assert events[-1][1]["cards"] == []  # a setting event is not a card

    with session(tmp_path / "b", update({"quote": "nope nope"}), progress=True) as (_, events):
        suggested = [d for n, d in events if n == "setting_suggested"]
        assert len(suggested) == 1 and suggested[0]["value"] == "Revolut"
        assert "setting_changed" not in [n for n, _ in events]


def test_the_plain_stream_is_unchanged(tmp_path: Path) -> None:
    with session(tmp_path, update({})) as (_, events):
        assert {n for n, _ in events} <= {"status", "token", "done"}


def test_two_settings_in_one_step_are_both_kept(tmp_path: Path) -> None:
    """'I bank with Revolut and have PAYBACK': the two tool calls run together and neither is lost."""
    text = "I bank with Revolut and have PAYBACK"
    base = {"op": "add", "mode": "apply", "reason": "You said so."}
    both = AIMessage(content="", tool_calls=[
        {"name": "update_setting", "id": "s1",
         "args": {**base, "key": "bank_providers", "value": "Revolut", "quote": "bank with Revolut"}},
        {"name": "update_setting", "id": "s2",
         "args": {**base, "key": "memberships", "value": "PAYBACK", "quote": "have PAYBACK"}},
    ])
    for run in range(5):
        model = ScriptedChatModel(script=[route_to("profile"), both, "Noted."])
        with TestClient(create_app(make_settings(tmp_path / str(run)), model, "demo")) as client:
            client.post("/conversations/c1/messages", json={"text": text})
            profile = client.get("/profile").json()
        assert (profile["bank_providers"], profile["memberships"]) == (["Revolut"], ["PAYBACK"]), run


def test_concurrent_applies_never_lose_an_edit(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "app.sqlite")
    editor = SettingsEditor(store, SettingsStore(store.path), load_catalog(), lambda: datetime(2026, 11, 25, tzinfo=UTC))
    names = [f"Card {i}" for i in range(12)]
    start = threading.Barrier(len(names))

    def add(name: str) -> None:
        start.wait()
        editor.apply("memberships", "add", name, "You said so.", "agent")

    with ThreadPoolExecutor(len(names)) as pool:
        list(pool.map(add, names))
    assert sorted(store.load().memberships) == sorted(names)
    log = SettingsStore(store.path)
    afters = sorted(len((log.change(i) or {})["after"]["memberships"]) for i in range(1, 13))
    assert afters == list(range(1, 13))  # each logged change saw the one before it
