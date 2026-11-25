"""Home's "Continue" list (UX 01): pure helpers and the page, against the live test API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from api_client import ApiClient
from cards_view import ago
from cards_view import md_escape
from continue_view import result_line
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "app.py")
NOW = datetime(2026, 11, 22, 17, 0, 0, tzinfo=UTC)
SONY = "Best price for Sony WH-1000XM5"


@pytest.mark.parametrize(
    ("gap", "text"),
    [
        (timedelta(seconds=0), "just now"),
        (timedelta(seconds=59), "just now"),
        (timedelta(seconds=-30), "just now"),  # a clock a little behind never says "in the future"
        (timedelta(minutes=1), "1 min ago"),
        (timedelta(minutes=5), "5 min ago"),
        (timedelta(minutes=59, seconds=59), "59 min ago"),
        (timedelta(hours=1), "1 h ago"),
        (timedelta(hours=2), "2 h ago"),
        (timedelta(hours=23, minutes=59), "23 h ago"),
        (timedelta(days=1), "1 d ago"),
        (timedelta(days=3), "3 d ago"),
    ],
)
def test_ago(gap: timedelta, text: str) -> None:
    assert ago(NOW, NOW - gap) == text


def test_result_line_uses_money_and_day_month() -> None:
    result = {
        "type": "deal",
        "product_name": "Sony WH-1000XM5",
        "total_cost": "268.99",
        "currency": "EUR",
        "shop": "AudioHub",
        "found_on": "2026-11-20",
    }
    assert result_line(result) == "Sony WH-1000XM5 · €268.99 at AudioHub · price from 20 Nov"


def test_md_escape_keeps_the_shoppers_characters_literal() -> None:
    assert md_escape("under $5 *now* :tada:") == r"under \$5 \*now\* \:tada\:"
    assert md_escape("Sony WH-1000XM5") == "Sony WH-1000XM5"
    assert md_escape("<b>hi</b>") == r"\<b\>hi\</b\>"


def test_result_line_is_empty_without_a_result() -> None:
    assert result_line(None) == ""


def finished_conversation(api_url: str, conversation: str = "done1") -> None:
    httpx.put(f"{api_url}/profile", json={"held_benefit_ids": [], "benefits_answered": True})
    httpx.post(f"{api_url}/conversations/{conversation}/messages", json={"text": SONY}).raise_for_status()


def open_home(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    return AppTest.from_file(APP, default_timeout=30).run()


def test_client_lists_conversations(api_url: str) -> None:
    finished_conversation(api_url)
    (item,) = ApiClient(api_url).conversations(3)
    assert item["id"] == "done1"
    assert item["title"] == SONY


def test_home_continues_a_finished_conversation(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    finished_conversation(api_url)
    at = open_home(api_url, monkeypatch)
    assert not at.exception
    text = " ".join(str(m.value) for m in at.markdown)
    assert "Continue" in text
    row = next(b for b in at.button if b.key == "continue-done1")
    assert SONY in row.label
    assert ":gray[~~€289.99~~] → **:green[€268.99]** at AudioHub · price from 20 Nov" in row.label
    row.click().run()
    assert not at.exception
    assert at.query_params["c"] == "done1"
    assert SONY in " ".join(str(m.value) for m in at.markdown)
    assert len(at.chat_message) >= 2


def test_home_shows_only_the_last_active_chat(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    for n in range(4):
        httpx.post(f"{api_url}/conversations/c{n}/messages", json={"text": f"hello {n}"})
    at = open_home(api_url, monkeypatch)
    keys = [b.key for b in at.button if str(b.key).startswith("continue-")]
    assert keys == ["continue-c3"]


def test_home_without_conversations_has_no_continue(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_home(api_url, monkeypatch)
    assert not at.exception
    assert "Continue" not in " ".join(str(m.value) for m in at.markdown)
    assert "continue-" not in " ".join(str(b.key) for b in at.button)


def test_a_failing_list_hides_the_section(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    finished_conversation(api_url)

    def broken(self: ApiClient, limit: int = 3) -> list[dict[str, object]]:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(ApiClient, "conversations", broken)
    at = open_home(api_url, monkeypatch)
    assert not at.exception
    assert "Continue" not in " ".join(str(m.value) for m in at.markdown)


def test_html_in_a_title_is_shown_as_typed(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    httpx.post(f"{api_url}/conversations/h1/messages", json={"text": "<b>hi</b> <script>x</script>"})
    at = open_home(api_url, monkeypatch)
    row = next(b for b in at.button if b.key == "continue-h1")
    assert r"**\<b\>hi\</b\> \<script\>x\</script\>**" in row.label
