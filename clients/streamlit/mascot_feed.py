"""The one place that turns app data (history, stream events) into a `MascotState`.

The mascot module never sees the API; this module never sees classes, timers or SVG.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from decimal import ROUND_FLOOR, Decimal, InvalidOperation
from typing import Any

import httpx
from api_client import StreamEvent
from cards_view import money
from mascot import MascotState


class TurnFeed:
    """Maps one turn's stream events to the states Buddy should show, in order.

    One per turn. Asking and Oops stick: `done` returns to them instead of Idle.
    """

    def __init__(self) -> None:
        self.badge = ""
        self._talked = False
        self._sticky: MascotState | None = None

    def states_for(self, event: StreamEvent) -> list[MascotState]:
        data = event.data
        if event.kind == "token":
            if self._talked:
                return []
            self._talked = True
            return [MascotState.TALKING]
        if event.kind == "status":
            searching = data.get("phase") == "searching" or "label" in data  # plain or progress stream
            return [MascotState.SEARCHING] if searching else []
        if event.kind in ("result", "partial_result"):
            return self._result(data if event.kind == "result" else data["card"])
        if event.kind in ("done", "final"):
            # The mood comes from the turn's outcome (docs/progress-stream.md), never from the reply text.
            if data.get("outcome") in ("none", "failed"):
                return [MascotState.OOPS]
            return [self._sticky or MascotState.IDLE]
        if event.kind == "error":
            return [MascotState.OOPS]
        return []

    def _result(self, card: dict[str, Any]) -> list[MascotState]:
        kind = card.get("type")
        if kind == "question":
            self._sticky = MascotState.ASKING
            return [MascotState.ASKING]
        if kind == "none":
            self._sticky = MascotState.OOPS
            return [MascotState.OOPS]
        if kind == "compare":
            over = any(item.get("over_budget") for item in card.get("items", []))
            return [MascotState.COMPARING, *([MascotState.OVER_BUDGET] if over else [])]
        if kind == "deal":
            states = [MascotState.FOUND_DEAL]
            # The saving comes from the pricing module (ADR 0002); here it is only compared and shown.
            saving = _decimal(card.get("saving"))
            if saving > 0:
                states.append(MascotState.SAVED)
                # Round down, never up: a saving is never overstated (ADR 0002). Under 1.00: no badge.
                whole = saving.quantize(Decimal("1"), rounding=ROUND_FLOOR)
                if whole >= 1:
                    self.badge = "+" + money(str(whole), str(card.get("currency", "EUR")))
            if card.get("big_saving") is True:
                states.append(MascotState.CELEBRATE)
            return states
        return []


def watch(
    events: Iterable[StreamEvent], feed: TurnFeed, tell: Callable[[list[MascotState]], None]
) -> Iterator[StreamEvent]:
    """Pass events through unchanged, telling `tell` the states each one maps to.

    A dropped connection tells Oops, then re-raises for `reply_tokens` to report.
    """
    try:
        for event in events:
            if states := feed.states_for(event):
                tell(states)
            yield event
    except httpx.HTTPError:
        tell([MascotState.OOPS])
        raise


def _decimal(value: object) -> Decimal:
    try:
        number = Decimal(str(value)) if value is not None else Decimal(0)
    except InvalidOperation:
        return Decimal(0)
    return number if number.is_finite() else Decimal(0)


def ended_state(group: dict[str, Any], *, newest: bool) -> MascotState:
    """The state an assistant reply ended in, for its avatar: its last card decides."""
    last = group["cards"][-1]["type"] if group["cards"] else None
    if last == "deal":
        return MascotState.FOUND_DEAL
    if last == "question" and newest:
        return MascotState.ASKING
    return MascotState.IDLE
