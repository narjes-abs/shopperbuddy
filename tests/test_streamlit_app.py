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
    assert "Best price for Sony WH-1000XM5, delivered by Friday" in page_text(at)


def button_labels(at: AppTest) -> list[str]:
    return [str(b.label) for b in at.button]


def click(at: AppTest, label: str) -> AppTest:
    return next(b for b in at.button if b.label == label).click().run()


def test_starter_shows_question_choices_and_header_badge(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at = click(at, "Best price for a product")
    assert not at.exception
    assert "I have a student discount" in button_labels(at)
    assert "No discounts" in button_labels(at)
    assert "Sample data" in page_text(at)


def test_no_discounts_choice_shows_deal_card(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(run_app(api_url, monkeypatch), "Best price for a product")
    at = click(at, "No discounts")
    assert not at.exception
    text = page_text(at)
    assert "€268.99" in text and "AudioHub" in text
    assert "No discounts" not in button_labels(at)


def test_help_me_choose_shows_four_tiles_and_best_fit(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at.chat_input[0].set_value("Headphones for flights under €300").run()
    assert not at.exception
    text = page_text(at)
    assert text.count('class="sb-tile') == 4
    assert "Best fit" in text


def test_reload_renders_cards_from_history(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = click(run_app(api_url, monkeypatch), "Best price for a product")
    at = click(at, "No discounts")
    reloaded = run_app(api_url, monkeypatch, at.query_params["c"])
    assert not reloaded.exception
    assert "€268.99" in page_text(reloaded)


def test_answered_question_has_no_buttons_after_reload(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(run_app(api_url, monkeypatch), "Best price for a product")
    at = click(at, "No discounts")
    reloaded = run_app(api_url, monkeypatch, at.query_params["c"])
    assert "Do you have one of these discounts?" in page_text(reloaded)
    # No choice buttons; what remains is the header gear and the deal card's details button.
    assert button_labels(reloaded) == ["⚙", "How is this calculated? ›"]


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
