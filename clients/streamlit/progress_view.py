"""A search in progress (docs/progress-stream.md): what is ready shows at once, in the slot the final cards take.

One line with the thinking Buddy says what runs ("Checking shop prices (2 of 4)"); each card that is ready
shows as compact rows. On `final` the rows give way to the full cards in the same slot, so nothing jumps.
"""

from __future__ import annotations

from html import escape
from typing import Any

import mascot
import setting_changes
from api_client import StreamEvent
from cards_view import money
from mascot import MascotState
from streamlit.delta_generator import DeltaGenerator

MORE_KEY = "more_available"  # {conversation_id: True} after a budget_hit, until "Search more" is tapped
BEST_SO_FAR = "Showing the best so far"
SEARCH_MORE = "Search more"
CONTINUE_TEXT = "Please continue the search."


def status_html(data: dict[str, Any]) -> str:
    count = f" ({data['done']} of {data['total']})" if data.get("total") else ""
    return (
        f'<div class="sb-progress">{mascot.render(MascotState.THINKING, 28)}'
        f"<span>{escape(str(data.get('label', '')))}{count}</span></div>"
    )


def rows_for(card: dict[str, Any]) -> list[tuple[str, str]]:
    """(name, amount) rows of one ready card; amounts come formatted from the API's pricing module."""
    currency = str(card.get("currency", "EUR"))
    if card.get("type") == "compare":
        return [(str(i["product"]["name"]), money(i["total_cost"], currency)) for i in card["items"]]
    if card.get("type") == "deal":
        best = card["best"]
        return [(f"{card['product']['name']} · {best['shop']}", money(best["total_cost"], currency))]
    if card.get("type") == "offer":
        return [(str(card.get("title", "")), "")]
    return []


def rows_html(cards: list[dict[str, Any]]) -> str:
    rows = "".join(
        f'<div class="sb-partial__row"><span>{escape(name)}</span><span>{escape(amount)}</span></div>'
        for card in cards
        for name, amount in rows_for(card)
    )
    return f'<div class="sb-partial">{rows}</div>' if rows else ""


class ProgressView:
    """Draws the progress line and the ready rows into two placeholders while a turn streams."""

    def __init__(self, line: DeltaGenerator, slot: DeltaGenerator, conversation_id: str = "") -> None:
        self.conversation_id = conversation_id
        self.line = line
        self.slot = slot
        self.ready: list[dict[str, Any]] = []
        self.budget_hit = False
        self.advice = False  # the reply is general advice no tool backs (the `final` event says so)

    def __call__(self, event: StreamEvent) -> None:
        if event.kind == "status":
            self.line.markdown(status_html(event.data), unsafe_allow_html=True)
        elif event.kind == "partial_result":
            card = event.data["card"]
            if card.get("type") != "question":  # a question shows whole once the reply is written
                self.ready.append(card)
                self.slot.markdown(rows_html(self.ready), unsafe_allow_html=True)
        elif event.kind == "budget_hit":
            self.budget_hit = True
        elif event.kind == "final":
            self.advice = bool(event.data.get("advice"))
        elif event.kind in ("setting_changed", "setting_suggested"):
            setting_changes.record(self.conversation_id, event.kind, event.data)

    def finish(self) -> None:
        self.line.empty()
        self.slot.empty()
