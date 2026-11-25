"""Agent-made Settings changes (docs/progress-stream.md): their words, and the chat's record of them.

An applied change (`setting_changed`) reads "Added Revolut to your banks · Undo"; a suggestion
(`setting_suggested`) asks "Add PAYBACK to your memberships and cards?". Both act through the API, so the chat and
the Settings tab always show the same state.
"""

from __future__ import annotations

from typing import Any

import streamlit as st

EVENTS_KEY = "setting_events"  # {conversation_id: [setting_changed / setting_suggested data]}, this session


def _what(label: str) -> str:
    return label[:1].lower() + label[1:]


def change_line(change: dict[str, Any]) -> str:
    value, where = change["value"], _what(change["label"])
    if change["op"] == "add":
        return f"Added {value} to your {where}"
    if change["op"] == "remove":
        return f"Removed {value} from your {where}"
    return f"Set your {where} to {value}"


def suggestion_line(suggestion: dict[str, Any], label: str) -> str:
    value, where = suggestion["value"], _what(label)
    if suggestion["op"] == "add":
        return f"Add {value} to your {where}?"
    if suggestion["op"] == "remove":
        return f"Remove {value} from your {where}?"
    return f"Set your {where} to {value}?"


def record(conversation_id: str, kind: str, data: dict[str, Any]) -> None:
    store: dict[str, list[dict[str, Any]]] = st.session_state.setdefault(EVENTS_KEY, {})
    store.setdefault(conversation_id, []).append({**data, "kind": kind})


def recorded(conversation_id: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = st.session_state.get(EVENTS_KEY, {}).get(conversation_id, [])
    return events
