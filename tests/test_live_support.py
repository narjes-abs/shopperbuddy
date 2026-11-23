"""The gate and the behaviour checks of the live-model suite, tested without any model."""

from __future__ import annotations

import pytest
from live_support import has_arrival_date, invented_prices, live_skip_reason

DEAL = {
    "type": "deal",
    "best": {"total_cost": "268.99", "shop": "AudioHub", "arrives_on": "2026-11-24"},
    "saving": "21.00",
    "breakdown": [{"description": "Shipping", "amount": "4.99"}],
}


def test_live_tests_are_skipped_without_the_switch() -> None:
    reason = live_skip_reason({"OPENROUTER_API_KEY": "k"})
    assert reason is not None and "SHOPPERBUDDY_LIVE=1" in reason


@pytest.mark.parametrize("switch", ["", "0", "true", "yes"])
def test_only_the_value_1_turns_the_switch_on(switch: str) -> None:
    env = {"SHOPPERBUDDY_LIVE": switch, "OPENROUTER_API_KEY": "k"}
    assert live_skip_reason(env) is not None


def test_switch_without_a_key_is_skipped_and_never_names_a_key_value() -> None:
    reason = live_skip_reason({"SHOPPERBUDDY_LIVE": "1"})
    assert reason is not None and "OPENROUTER_API_KEY" in reason


def test_switch_and_key_run_the_live_tests() -> None:
    assert live_skip_reason({"SHOPPERBUDDY_LIVE": "1", "OPENROUTER_API_KEY": "secret-value"}) is None


def test_skip_reason_never_contains_the_key() -> None:
    reason = live_skip_reason({"SHOPPERBUDDY_LIVE": "0", "OPENROUTER_API_KEY": "secret-value"})
    assert reason is not None and "secret-value" not in reason


@pytest.mark.parametrize(
    ("text", "invented"),
    [
        ("Best total is 268.99 at AudioHub.", []),
        ("Here is the lowest total cost.", []),
        ("About €250 at AudioHub.", ["250"]),
        ("It costs 268,99 EUR", []),  # decimal comma, same number as the card
        ("Saves you 21.01 euro", ["21.01"]),
        ("Ships in 3 days", []),  # not a price: no currency sign or "euro/EUR" next to it
        ("Price: €0.01", ["0.01"]),
        ("The total is 249.99 at AudioHub.", ["249.99"]),  # no currency sign
        ("The total is 268,99 at AudioHub.", []),
        ("Ships on 2026-11-24, in 3 days", []),  # a date and a count are not prices
    ],
)
def test_prices_in_the_reply_must_come_from_the_card(text: str, invented: list[str]) -> None:
    assert invented_prices(text, DEAL) == invented


def test_deal_card_shows_an_arrival_date() -> None:
    assert has_arrival_date(DEAL)
    assert not has_arrival_date({"best": {"arrives_on": ""}})
    assert not has_arrival_date({"best": {"arrives_on": "soon"}})
    assert not has_arrival_date({})
