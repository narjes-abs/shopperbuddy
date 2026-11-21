"""The Streamlit app, driven by AppTest against a live test API (conftest)."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from conftest import free_port

APP = str(Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "app.py")


def run_app(api_url: str, monkeypatch: pytest.MonkeyPatch, conversation: str | None = None) -> AppTest:
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    at = AppTest.from_file(APP, default_timeout=30)
    if conversation:
        at.query_params["c"] = conversation
    return at.run()


def page_text(at: AppTest) -> str:
    return " ".join(str(m.value) for m in at.markdown)


def test_home_state_asks_what_you_are_shopping_for(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    assert not at.exception
    assert "What are you shopping for?" in page_text(at)
    assert [b.label for b in at.button] == ["Best price for a product", "Help me choose"]
    assert "Demo model" in page_text(at)


def test_chat_input_shows_message_and_streamed_reply(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at.chat_input[0].set_value("hello").run()
    assert not at.exception
    text = page_text(at)
    assert "hello" in text
    assert "Demo model" in text
    assert "What are you shopping for?" not in text


def test_starter_button_sends_its_example_like_chat_input(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at.button[0].click().run()
    assert not at.exception
    assert len(at.chat_message) == 2
    assert "What is the best price for" in page_text(at)


def test_reload_with_same_conversation_id_keeps_history(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at.chat_input[0].set_value("hello again").run()
    conversation = at.query_params["c"]
    reloaded = run_app(api_url, monkeypatch, conversation)
    assert "hello again" in page_text(reloaded)
    assert "What are you shopping for?" not in page_text(reloaded)


def test_chat_input_stops_at_the_api_text_limit(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    assert at.chat_input[0].proto.max_chars == 4000


def test_invalid_conversation_id_starts_a_fresh_conversation(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch, "a.b")
    assert not at.error
    assert "What are you shopping for?" in page_text(at)
    assert at.query_params["c"] != "a.b"


def test_unreachable_api_shows_friendly_error_without_traceback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = run_app(f"http://127.0.0.1:{free_port()}", monkeypatch)
    assert not at.exception
    assert any("scripts/dev.sh" in e.value for e in at.error)
