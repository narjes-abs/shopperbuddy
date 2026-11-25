"""The History tab (view=history): every chat but the last active one, which Home shows."""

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


def test_home_shows_the_last_chat_and_the_history_tab_lists_the_others_newest_first(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(api_url, monkeypatch, ["first q", "second q", "third q", "fourth q"])
    home = run_app(api_url, monkeypatch)
    assert len(continue_rows(home)) == 1 and "Fourth q" in continue_rows(home)[0]
    assert not [b for b in home.button if b.label == "All chats"]
    page = click(home, "History")
    assert page.query_params["view"] == "history"
    listed = rows(page)
    assert [next(t for t in ("Third q", "Second q", "First q") if t in row) for row in listed] == [
        "Third q",
        "Second q",
        "First q",
    ]


def test_history_lists_one_row_per_title() -> None:
    from continue_view import clean_title, distinct_by_title

    items = [{"title": t} for t in ("Cheaper alternatives", "cheaper  alternatives", "Other")]
    assert [i["title"] for i in distinct_by_title(items)] == ["Cheaper alternatives", "Other"]
    assert clean_title("help me compare noise cancelling headphones for long flights") == "Help me compare noise cancelling…"


def test_clicking_a_row_opens_that_conversation(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = seed(api_url, monkeypatch, ["alpha q", "beta q"])
    page = open_history(api_url, monkeypatch)
    row = next(b for b in page.button if "Alpha q" in str(b.label) and str(b.key).startswith("history-row-"))
    at = row.click().run()
    assert at.query_params["view"] == "chat"
    assert at.query_params["c"] == ids[0]
    assert "alpha q" in page_text(at)


def test_home_tab_from_history_shows_home(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seed(api_url, monkeypatch, ["only q"])
    at = click(open_history(api_url, monkeypatch), "Home")
    assert "What are you shopping for today?" in page_text(at)
    assert "view" not in at.query_params


def test_a_conversation_has_no_menu_button(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = run_app(api_url, monkeypatch).chat_input[0].set_value("menu q").run()
    assert not [b for b in at.button if str(b.key).startswith("menu-")]
    assert "⋮" not in [str(b.label) for b in at.button]
    page = next(b for b in at.button if b.key == "tab-history").click().run()
    assert page.query_params["view"] == "history"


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
    seed(api_url, monkeypatch, ["<b>bold</b> & <script>x</script>", "newest q"])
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
    assert "No other chats yet. Your last chat is on Home." in page_text(at)
    assert EMPTY_LINE not in page_text(at)
    assert 'class="buddy buddy--idle"' not in page_text(at)


def test_history_title_uses_the_page_header_class(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_history(api_url, monkeypatch)
    html = [m.value for m in at.markdown]
    assert '<div class="sb-header sb-header--page">History</div>' in html


def test_assistant_bubble_keeps_room_below_a_last_card() -> None:
    """Streamlit's markdown block pulls its bottom edge up 16px, so a card or button at the end of a reply
    would touch the bubble's edge without extra bottom padding."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "header.css").read_text()
    rule = css.split('[data-testid="stChatMessage"]:has(.sb-card, [data-testid="stButton"]) {', 1)[1].split("}", 1)[0]
    assert "padding-bottom: var(--sb-space-lg);" in rule
