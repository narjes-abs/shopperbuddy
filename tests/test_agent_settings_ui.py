"""Agent-made Settings changes in the chat: "Added Revolut to your banks · Undo", and Add / Not now on a suggestion."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from api_client import ApiClient, StreamEvent
from setting_changes import change_line, suggestion_line
from test_streamlit_app import run_app

CHANGED = {"id": 3, "key": "bank_providers", "op": "add", "value": "Revolut", "reason": "said so", "label": "Banks"}
SUGGESTED = {"id": 8, "key": "memberships", "op": "add", "value": "PAYBACK", "reason": "", "label": "Memberships and cards"}


def test_the_words_for_a_change_and_a_suggestion() -> None:
    assert change_line(CHANGED) == "Added Revolut to your banks"
    assert change_line({**CHANGED, "op": "remove"}) == "Removed Revolut from your banks"
    assert suggestion_line(SUGGESTED, "Memberships and cards") == "Add PAYBACK to your memberships and cards?"


def chat_with(api_url: str, monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> Any:
    def fake_send(self: ApiClient, conversation_id: str, text: str, about: Any = None, progress: bool = False) -> Iterator[StreamEvent]:
        yield StreamEvent("setting_changed", CHANGED)
        yield StreamEvent("setting_suggested", SUGGESTED)
        yield StreamEvent("token", {"text": "Noted."})
        yield StreamEvent("final", {"cards": [], "outcome": "found"})

    monkeypatch.setattr(ApiClient, "send", fake_send)
    monkeypatch.setattr(ApiClient, "setting_suggestions", lambda self: [] if calls else [SUGGESTED])
    for name in ("undo_change", "accept_suggestion", "dismiss_suggestion"):
        monkeypatch.setattr(ApiClient, name, lambda self, i, name=name: calls.append(f"{name}:{i}"))
    return run_app(api_url, monkeypatch).chat_input[0].set_value("I bank with Revolut").run()


def test_the_chat_shows_the_change_with_undo_and_the_suggestion_with_two_choices(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = chat_with(api_url, monkeypatch, [])
    assert "Added Revolut to your banks" in [str(c.value) for c in at.caption]
    assert {"setting-undo-3", "setting-accept-8", "setting-dismiss-8"} <= {str(b.key) for b in at.button}


def test_undo_and_add_act_through_the_api_and_the_card_goes_away(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    at = chat_with(api_url, monkeypatch, calls)
    at = next(b for b in at.button if b.key == "setting-accept-8").click().run()
    assert calls == ["accept_suggestion:8"] and "setting-accept-8" not in {str(b.key) for b in at.button}
    at = next(b for b in at.button if b.key == "setting-undo-3").click().run()
    assert calls[-1] == "undo_change:3"
    assert "Added Revolut to your banks · undone" in [str(c.value) for c in at.caption]
