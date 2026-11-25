"""The one place that turns app data into a MascotState (the module never sees the API)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from api_client import StreamEvent
from mascot import MascotState
from mascot_feed import TurnFeed, ended_state, watch


def group(*cards: dict[str, Any]) -> dict[str, Any]:
    return {"role": "assistant", "texts": ["hi"], "cards": list(cards)}


def test_a_reply_ending_in_a_deal_shows_found_a_deal() -> None:
    reply = group({"type": "question"}, {"type": "deal"})
    assert ended_state(reply, newest=False) is MascotState.FOUND_DEAL


def test_only_the_newest_open_question_keeps_asking() -> None:
    assert ended_state(group({"type": "question"}), newest=True) is MascotState.ASKING
    assert ended_state(group({"type": "question"}), newest=False) is MascotState.IDLE


def test_text_and_compare_replies_end_idle() -> None:
    assert ended_state(group(), newest=True) is MascotState.IDLE
    assert ended_state(group({"type": "compare"}), newest=True) is MascotState.IDLE


def test_watch_passes_events_through_and_tells_their_states() -> None:
    told: list[list[MascotState]] = []
    events = [ev("token", text="a"), ev("token", text="b"), ev("done")]
    assert list(watch(events, TurnFeed(), told.append)) == events
    assert told == [[MascotState.TALKING], [MascotState.IDLE]]


def test_watch_tells_oops_when_the_connection_drops() -> None:
    def broken() -> Iterator[StreamEvent]:
        yield ev("token", text="a")
        raise httpx.ReadError("gone")

    told: list[list[MascotState]] = []
    with pytest.raises(httpx.ReadError):
        list(watch(broken(), TurnFeed(), told.append))
    assert told[-1] == [MascotState.OOPS]


def ev(kind: str, **data: Any) -> StreamEvent:
    return StreamEvent(kind, data)  # type: ignore[arg-type]


def test_tokens_talk_once_per_turn() -> None:
    feed = TurnFeed()
    assert feed.states_for(ev("token", text="Hi")) == [MascotState.TALKING]
    assert feed.states_for(ev("token", text=" there")) == []


def test_status_searching_shows_searching() -> None:
    assert TurnFeed().states_for(ev("status", phase="searching")) == [MascotState.SEARCHING]
    assert TurnFeed().states_for(ev("status", phase="other")) == []


def test_question_asks_and_done_keeps_asking() -> None:
    feed = TurnFeed()
    assert feed.states_for(ev("result", type="question")) == [MascotState.ASKING]
    assert feed.states_for(ev("token", text="Pick one")) == [MascotState.TALKING]
    assert feed.states_for(ev("done")) == [MascotState.ASKING]


def test_compare_with_an_over_budget_item_is_comparing_then_shocked() -> None:
    feed = TurnFeed()
    card = {"items": [{"over_budget": False}, {"over_budget": True}]}
    assert feed.states_for(ev("result", type="compare", **card)) == [
        MascotState.COMPARING,
        MascotState.OVER_BUDGET,
    ]
    assert TurnFeed().states_for(ev("result", type="compare", items=[])) == [MascotState.COMPARING]


def test_deal_with_a_saving_plays_found_saved_and_badge() -> None:
    feed = TurnFeed()
    assert feed.states_for(ev("result", type="deal", saving="31.01", big_saving=False)) == [
        MascotState.FOUND_DEAL,
        MascotState.SAVED,
    ]
    assert feed.badge == "+€31"


def test_big_saving_celebrates_and_no_saving_is_just_a_deal() -> None:
    big = TurnFeed().states_for(ev("result", type="deal", saving="80.50", big_saving=True))
    assert big == [MascotState.FOUND_DEAL, MascotState.SAVED, MascotState.CELEBRATE]
    plain = TurnFeed()
    assert plain.states_for(ev("result", type="deal", saving="0.00", big_saving=False)) == [
        MascotState.FOUND_DEAL
    ]
    assert plain.badge == ""
    assert TurnFeed().states_for(ev("result", type="deal")) == [MascotState.FOUND_DEAL]


def test_badge_rounds_the_saving_down_to_whole_euros() -> None:
    feed = TurnFeed()
    feed.states_for(ev("result", type="deal", saving="12.50", big_saving=False, currency="EUR"))
    assert feed.badge == "+€12"
    feed = TurnFeed()
    feed.states_for(ev("result", type="deal", saving="40.99", big_saving=False, currency="EUR"))
    assert feed.badge == "+€40"


def test_saving_under_one_euro_has_no_badge() -> None:
    feed = TurnFeed()
    feed.states_for(ev("result", type="deal", saving="0.01", big_saving=False, currency="EUR"))
    assert feed.badge == ""
    feed.states_for(ev("result", type="deal", saving="1.00", big_saving=False, currency="EUR"))
    assert feed.badge == "+€1"


def test_badge_uses_the_offer_currency_symbol() -> None:
    feed = TurnFeed()
    feed.states_for(ev("result", type="deal", saving="12.50", big_saving=False, currency="USD"))
    assert feed.badge == "+$12"
    feed = TurnFeed()
    feed.states_for(ev("result", type="deal", saving="12.50", big_saving=False, currency="CHF"))
    assert feed.badge == "+CHF 12"


def test_not_found_and_errors_are_oops_and_done_keeps_oops() -> None:
    feed = TurnFeed()
    not_found = ev("result", type="none", message="Not in the catalog, and no price source lists it.")
    assert feed.states_for(not_found) == [MascotState.OOPS]
    feed.states_for(ev("token", text="Sorry, not in the catalog."))
    assert feed.states_for(ev("done")) == [MascotState.OOPS]
    assert TurnFeed().states_for(ev("error", message="x")) == [MascotState.OOPS]


def test_done_after_a_question_says_nothing_new_and_after_talking_goes_idle() -> None:
    asked = TurnFeed()
    asked.states_for(ev("result", type="question"))
    asked.states_for(ev("token", text="Pick one"))
    assert asked.states_for(ev("done")) == [MascotState.ASKING]
    talked = TurnFeed()
    talked.states_for(ev("token", text="ok"))
    assert talked.states_for(ev("done")) == [MascotState.IDLE]
