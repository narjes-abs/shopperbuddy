"""Progressive results (docs/progress-stream.md): ready rows while a search runs, full cards on final."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from api_client import ApiClient, StreamEvent, reply_tokens
from mascot import MascotState
from mascot_feed import TurnFeed
from progress_view import BEST_SO_FAR, MORE_KEY, SEARCH_MORE, rows_html, status_html
from test_streamlit_app import page_text, run_app

COMPARE = {
    "type": "compare", "currency": "EUR", "need": "headphones", "budget": None, "metrics": [],
    "items": [
        {"product": {"id": "a", "name": "Sony WH-1000XM5"}, "total_cost": "268.99"},
        {"product": {"id": "b", "name": "Bose QC Ultra"}, "total_cost": "278.99"},
    ],
}


def stream(*events: tuple[str, dict[str, Any]]) -> list[StreamEvent]:
    return [StreamEvent(kind, data) for kind, data in events]  # type: ignore[arg-type]


def test_reply_tokens_collects_ready_cards_reports_progress_and_stops_at_final() -> None:
    seen: list[str] = []
    cards: list[dict[str, Any]] = []
    events = stream(
        ("status", {"label": "Checking shop prices", "done": 0, "total": 4}),
        ("partial_result", {"card": COMPARE}),
        ("token", {"text": "Here you go."}),
        ("final", {"cards": [COMPARE], "outcome": "found"}),
        ("token", {"text": "never"}),
    )
    text = "".join(reply_tokens(events, cards, lambda e: seen.append(e.kind)))
    assert text == "Here you go." and cards == [COMPARE]
    assert seen == ["status", "partial_result", "final"]  # final tells the page whether the reply is advice


def test_the_status_line_says_what_runs_and_how_far() -> None:
    html = status_html({"label": "Checking shop prices", "done": 2, "total": 4})
    assert "Checking shop prices (2 of 4)" in html and "buddy--thinking" in html


def test_ready_rows_show_each_product_with_its_total() -> None:
    html = rows_html([COMPARE])
    assert html.count('class="sb-partial__row"') == 2
    assert "Sony WH-1000XM5" in html and "€268.99" in html


def test_the_mood_comes_from_the_outcome_not_the_text() -> None:
    feed = TurnFeed()
    assert feed.states_for(StreamEvent("final", {"outcome": "none", "text": "Found it!"})) == [MascotState.OOPS]
    assert TurnFeed().states_for(StreamEvent("final", {"outcome": "found", "text": "Sorry"})) == [MascotState.IDLE]


def test_a_budget_hit_shows_the_best_so_far_and_search_more_continues(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []

    def fake_send(self: ApiClient, conversation_id: str, text: str, about: Any = None, progress: bool = False) -> Iterator[StreamEvent]:
        sent.append(text)
        yield from stream(
            ("budget_hit", {"limit": "tool_calls", "message": "stopped"}),
            ("token", {"text": "I stopped here to keep this quick."}),
            ("final", {"cards": [], "outcome": "found", "more_available": True}),
        )

    monkeypatch.setattr(ApiClient, "send", fake_send)
    at = run_app(api_url, monkeypatch).chat_input[0].set_value("headphones").run()
    assert not at.exception, at.exception
    assert BEST_SO_FAR in " ".join(str(c.value) for c in at.caption)
    assert at.session_state[MORE_KEY]
    at = next(b for b in at.button if b.label == SEARCH_MORE).click().run()
    assert sent == ["headphones", "Please continue the search."]
