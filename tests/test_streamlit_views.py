"""UX 02: the URL decides the screen; Back and New chat keep every conversation."""

from __future__ import annotations

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from test_streamlit_app import click, page_text, run_app
from api_client import CONVERSATION_ID
from views import route

VALID = "abc123"


def test_route_without_params_is_home() -> None:
    assert route({}, False) == "home"
    assert route({}, True) == "home"


def test_route_old_link_with_history_is_chat_without_is_home() -> None:
    assert route({"c": VALID}, True) == "chat"
    assert route({"c": VALID}, False) == "home"


def test_route_view_chat_with_valid_c_is_chat() -> None:
    assert route({"view": "chat", "c": VALID}, False) == "chat"


def test_route_invalid_c_or_unknown_view_is_home_never_an_error() -> None:
    assert route({"view": "chat", "c": "a.b"}, True) == "home"
    assert route({"view": "chat"}, True) == "home"
    assert route({"c": "a.b"}, True) == "home"
    assert route({"view": "nope"}, True) == "home"
    assert route({"view": "nope", "c": VALID}, True) == "home"


def chat_started(api_url: str, monkeypatch: pytest.MonkeyPatch, text: str = "hello") -> AppTest:
    return run_app(api_url, monkeypatch).chat_input[0].set_value(text).run()


def test_first_message_from_home_sets_view_chat_and_a_valid_id(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = chat_started(api_url, monkeypatch)
    assert at.query_params["view"] == "chat"
    assert CONVERSATION_ID.fullmatch(at.query_params["c"])


def test_back_shows_home_without_c_and_deletes_nothing(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = chat_started(api_url, monkeypatch)
    conversation = at.query_params["c"]
    at = click(at, "←")
    assert not at.exception
    assert "What are you shopping for today?" in page_text(at)
    assert "c" not in at.query_params
    messages = httpx.get(f"{api_url}/conversations/{conversation}").json()["messages"]
    assert len(messages) == 2


def test_new_chat_opens_home_and_the_next_message_is_a_second_conversation(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = chat_started(api_url, monkeypatch)
    first = at.query_params["c"]
    at = click(at, "New chat")
    assert "What are you shopping for today?" in page_text(at)
    at.chat_input[0].set_value("second").run()
    assert at.query_params["c"] != first
    assert len(httpx.get(f"{api_url}/conversations").json()["conversations"]) == 2


def test_page_with_only_c_of_a_conversation_with_history_shows_its_messages(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = chat_started(api_url, monkeypatch, "remember me")
    reopened = run_app(api_url, monkeypatch, at.query_params["c"])
    assert "remember me" in page_text(reopened)


def test_conversation_header_has_buddy_title_demo_chip_and_no_env_hint(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = chat_started(api_url, monkeypatch)
    headers = [str(m.value) for m in at.markdown if 'class="sb-header"' in str(m.value)]
    assert len(headers) == 1
    assert "buddy--" in headers[0] and "ShopperBuddy" in headers[0] and "Demo" in headers[0]
    assert ".env" not in page_text(at)
    assert "Sample data" not in page_text(at)


def test_compare_tiles_each_carry_the_sample_data_mark(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at.chat_input[0].set_value("Headphones for flights under €300").run()
    assert "Prices from the sample catalog" not in page_text(at)
    tiles = [str(m.value) for m in at.markdown if 'class="sb-tile' in str(m.value)]
    assert len(tiles) == 4 and all("sample data" in t for t in tiles)
