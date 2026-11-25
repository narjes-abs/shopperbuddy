"""The one price drawing (owner, demo polish): struck reference → price → saving chip, from card data only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from continue_view import result_md
from price_view import Price, deal_price, posted_ago, price_html, price_md, trend_price
from product_card import from_trend_card, product_card_html


def deal(saving: str = "21.00", others: bool = True) -> dict[str, Any]:
    best = {"shop": "AudioHub", "total_cost": "268.99"}
    rest = [{"shop": "TechMarkt", "total_cost": "289.99"}] if others else []
    return {"best": best, "others": rest, "saving": saving, "currency": "EUR"}


def test_a_deal_is_struck_against_the_next_shop_with_the_saving_chip() -> None:
    html = price_html(deal_price(deal()))
    assert '<s class="sb-price__was">€289.99</s>' in html
    assert '<span class="sb-price__now">€268.99</span>' in html
    assert "−€21.00" in html
    assert html.index("€289.99") < html.index("→") < html.index("€268.99") < html.index("−€21.00")


@pytest.mark.parametrize("card", [deal(saving="0.00"), deal(others=False)])
def test_no_reference_or_no_saving_draws_the_price_alone(card: dict[str, Any]) -> None:
    html = price_html(deal_price(card))
    assert "<s " not in html and "→" not in html and "−" not in html
    assert "€268.99" in html


def test_the_chip_can_be_left_out_where_it_does_not_fit() -> None:
    html = price_html(deal_price(deal()), chip=False)
    assert "€289.99" in html and "−€21.00" not in html


def test_every_amount_is_escaped() -> None:
    html = price_html(Price("<1>", "EUR", "<2>", "<3>"))
    assert "<1>" not in html and "&lt;1&gt;" in html and "&lt;2&gt;" in html


def test_a_trend_card_is_struck_only_with_a_reference_amount() -> None:
    card = {"amount": "199.00", "currency": "EUR", "reference_amount": "259.00", "saving_amount": "60.00"}
    assert "€259.00" in price_html(trend_price(card))
    assert "<s " not in price_html(trend_price({**card, "reference_amount": None}))


def test_markdown_price_for_a_history_row() -> None:
    assert price_md(Price("268.99", "EUR")) == "**:green[€268.99]**"
    assert price_md(Price("268.99", "EUR", "289.99")) == ":gray[~~€289.99~~] → **:green[€268.99]**"
    old_row = {"product_name": "Sony", "total_cost": "268.99", "currency": "EUR", "shop": "A", "found_on": "2026-11-20"}
    assert "~~" not in result_md(old_row)  # rows saved before the reference was kept draw the price alone


NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("delta", "text"),
    [
        (timedelta(seconds=30), "just now"),
        (timedelta(minutes=5), "5 min ago"),
        (timedelta(hours=3), "3 h ago"),
        (timedelta(days=1, hours=2), "yesterday"),
        (timedelta(days=2), "2 days ago"),
    ],
)
def test_posted_ago_in_words(delta: timedelta, text: str) -> None:
    assert posted_ago(NOW, NOW - delta) == text


def mydealz_card(**changes: object) -> dict[str, Any]:
    base = {
        "id": "m1", "kind": "deal_site", "title": "Sony WH-1000XM5", "picture": {"icon": "🎧", "tint": 1},
        "amount": "239.00", "amount_label": "offer_price", "currency": "EUR", "shop": "Amazon",
        "reasons": [], "sample": False, "reference_amount": "299.00", "saving_amount": "60.00",
        "posted_at": (NOW - timedelta(days=2)).isoformat(), "found_on": "2026-11-25",
    }
    return {**base, **changes}


def test_a_deal_site_card_shows_when_it_was_posted_not_when_it_was_fetched() -> None:
    html = product_card_html(from_trend_card(mydealz_card()), now=NOW)
    assert "Amazon · 2 days ago" in html
    assert "price from" not in html
    assert "€299.00" in html and "€239.00" in html


def test_without_posted_at_the_card_keeps_the_price_date() -> None:
    html = product_card_html(from_trend_card(mydealz_card(posted_at=None, reference_amount=None)), now=NOW)
    assert "Amazon · price from 25 Nov" in html
    assert "<s " not in html


def test_a_posted_time_without_a_zone_is_read_as_utc() -> None:
    assert posted_ago(NOW, datetime(2026, 11, 23, 12, 0)) == "2 days ago"
