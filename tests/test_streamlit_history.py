"""UX 03: the All chats page (view=history), reached from Home and from the conversation menu."""

from __future__ import annotations

import pytest
from streamlit.testing.v1 import AppTest

from test_streamlit_app import APP, click, page_text, run_app
from views import route

EMPTY_LINE = "No chats yet. Ask anything to start one."


def test_route_view_history_is_history_with_or_without_c() -> None:
    assert route({"view": "history"}, False) == "history"
    assert route({"view": "history", "from": "abc123"}, True) == "history"


def seed(api_url: str, monkeypatch: pytest.MonkeyPatch, titles: list[str]) -> list[str]:
    """One conversation per title, oldest first; returns their ids."""
    ids = []
    for title in titles:
        at = run_app(api_url, monkeypatch).chat_input[0].set_value(title).run()
        ids.append(at.query_params["c"])
    return ids


def rows(at: AppTest) -> list[str]:
    return [str(b.label) for b in at.button if str(b.key).startswith("history-row-")]


def continue_rows(at: AppTest) -> list[str]:
    return [str(b.label) for b in at.button if str(b.key).startswith("continue-")]


def open_history(api_url: str, monkeypatch: pytest.MonkeyPatch, **params: str) -> AppTest:
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["view"] = "history"
    for key, value in params.items():
        at.query_params[key] = value
    return at.run()


def test_home_shows_three_rows_and_all_chats_which_lists_all_four_newest_first(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(api_url, monkeypatch, ["first q", "second q", "third q", "fourth q"])
    home = run_app(api_url, monkeypatch)
    assert len(continue_rows(home)) == 3
    page = click(home, "All chats")
    listed = rows(page)
    assert len(listed) == 4
    assert [next(t for t in ("fourth q", "third q", "second q", "first q") if t in row) for row in listed] == [
        "fourth q",
        "third q",
        "second q",
        "first q",
    ]


def test_clicking_a_row_opens_that_conversation(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = seed(api_url, monkeypatch, ["alpha q", "beta q"])
    page = open_history(api_url, monkeypatch)
    row = next(b for b in page.button if "alpha q" in str(b.label) and str(b.key).startswith("history-row-"))
    at = row.click().run()
    assert at.query_params["view"] == "chat"
    assert at.query_params["c"] == ids[0]
    assert "alpha q" in page_text(at)


def test_back_from_home_entry_shows_home(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seed(api_url, monkeypatch, ["only q"])
    page = click(run_app(api_url, monkeypatch), "All chats")
    at = click(page, "←")
    assert "What are you shopping for today?" in page_text(at)
    assert "view" not in at.query_params


def test_back_from_the_conversation_menu_shows_that_conversation(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch).chat_input[0].set_value("menu q").run()
    conversation = at.query_params["c"]
    page = click(at, "All chats")
    assert page.query_params["view"] == "history"
    back = click(page, "←")
    assert back.query_params["c"] == conversation
    assert back.query_params["view"] == "chat"
    assert "menu q" in page_text(back)


def test_menu_lists_all_chats_between_new_chat_and_settings(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch).chat_input[0].set_value("order q").run()
    labels = [str(b.label) for b in at.button]
    assert labels.index("New chat") + 1 == labels.index("All chats") == labels.index("Settings") - 1


def test_new_chat_on_the_page_shows_home(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seed(api_url, monkeypatch, ["some q"])
    at = click(open_history(api_url, monkeypatch), "New chat")
    assert "What are you shopping for today?" in page_text(at)
    assert "view" not in at.query_params


def test_history_with_no_conversation_shows_the_empty_line_and_no_row(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_history(api_url, monkeypatch)
    assert not at.exception
    assert EMPTY_LINE in page_text(at)
    assert rows(at) == []


def test_history_page_draws_html_in_a_title_as_text(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(api_url, monkeypatch, ["<b>bold</b> & <script>x</script>"])
    at = open_history(api_url, monkeypatch)
    assert len(rows(at)) == 1
    assert "<script>" not in page_text(at).replace("\\<script\\>", "")


def test_new_chat_on_the_page_is_the_primary_action_not_a_row(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(api_url, monkeypatch, ["some q"])
    at = open_history(api_url, monkeypatch)
    new_chat = next(b for b in at.button if b.key == "history-new-chat")
    assert new_chat.proto.type == "primary"
    assert all(b.proto.type != "primary" for b in at.button if str(b.key).startswith("history-row-"))


def test_empty_history_shows_idle_buddy_next_to_the_hint(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_history(api_url, monkeypatch)
    text = page_text(at)
    assert 'class="buddy buddy--idle"' in text
    assert text.index('class="buddy buddy--idle"') < text.index(EMPTY_LINE)


def test_history_with_a_conversation_shows_no_empty_state_buddy(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from api_client import ApiClient

    list(ApiClient(api_url).send("one", "hello"))
    at = open_history(api_url, monkeypatch)
    assert EMPTY_LINE not in page_text(at)
    assert 'class="buddy buddy--idle"' not in page_text(at)


def test_all_chats_title_uses_the_page_header_class_so_it_sits_level_with_the_back_arrow(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_history(api_url, monkeypatch)
    html = [m.value for m in at.markdown]
    assert '<div class="sb-header sb-header--page">All chats</div>' in html


def test_assistant_bubble_keeps_room_below_a_last_card() -> None:
    """Streamlit's markdown block pulls its bottom edge up 16px, so a card or button at the end of a reply
    would touch the bubble's edge without extra bottom padding."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "header.css").read_text()
    rule = css.split('[data-testid="stChatMessage"]:has(.sb-card, [data-testid="stButton"]) {', 1)[1].split("}", 1)[0]
    assert "padding-bottom: var(--sb-space-lg);" in rule
