"""UX 11: ask about a product from its page, and the "About:" line in the conversation."""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest

from test_streamlit_app import click, run_app
from test_streamlit_product import SONY, open_product, page_text


def typed(at: AppTest, text: str) -> AppTest:
    return at.chat_input[0].set_value(text).run()


def test_product_page_offers_its_prompts_and_an_ask_bar(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = open_product(api_url, monkeypatch, SONY)
    labels = {str(b.key): str(b.label) for b in at.button if str(b.key).startswith("prompt-")}
    assert labels == {
        "prompt-my_discounts": "Do my discounts apply?",
        "prompt-alternatives": "Cheaper alternatives?",
    }
    assert at.chat_input[0].placeholder == "Ask about Sony WH-1000XM5"


def test_a_prompt_opens_a_conversation_about_the_product(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = click(open_product(api_url, monkeypatch, SONY), "Cheaper alternatives?")
    assert not at.exception
    assert at.query_params["view"] == "chat"
    assert at.query_params["c"]
    assert any(b.label == "About: Sony WH-1000XM5" for b in at.button)
    assert page_text(at).count('class="sb-tile') >= 2


def test_typing_in_the_ask_bar_asks_about_the_product(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = open_product(api_url, monkeypatch, SONY)
    at = at.chat_input[0].set_value("Is it a good price?").run()
    assert not at.exception
    assert at.query_params["view"] == "chat"
    assert "Is it a good price?" in page_text(at)
    at = click(at, "No discounts")  # the demo model asks the benefits question first
    assert "AudioHub" in page_text(at)
    assert "€268.99" in page_text(at)
    assert any(b.label == "About: Sony WH-1000XM5" for b in at.button)


def test_the_about_line_stays_after_a_reload(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = typed(open_product(api_url, monkeypatch, SONY), "Is it a good price?")
    again = run_app(api_url, monkeypatch, at.query_params["c"])
    again.query_params["view"] = "chat"
    again = again.run()
    assert any(b.label == "About: Sony WH-1000XM5" for b in again.button)


def test_the_about_line_links_back_to_the_page(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = typed(open_product(api_url, monkeypatch, SONY), "Is it a good price?")
    conversation = at.query_params["c"]
    at = click(at, "About: Sony WH-1000XM5")
    assert at.query_params["view"] == "product"
    assert at.query_params["p"] == SONY
    assert at.query_params["from"] == "chat"
    assert at.query_params["c"] == conversation


def test_a_conversation_from_home_has_no_about_line(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = run_app(api_url, monkeypatch)
    at = typed(at, "Best price for Sony WH-1000XM5")
    assert not any(str(b.label).startswith("About:") for b in at.button)
