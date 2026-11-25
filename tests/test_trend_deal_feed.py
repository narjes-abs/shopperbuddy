"""Live deal feed (mydealz shape): typed amount, old price, shop, posted time, and the picked cards."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from shopperbuddy.config import TrendSource, load_settings
from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.trend_feeds import candidates_from_feed, was_price
from shopperbuddy.trends import Picked, TrendRules, pick

ROOT = Path(__file__).parent.parent
FIXTURE = Path(__file__).parent / "fixtures" / "feeds" / "mydealz_recorded.xml"
NOW = datetime(2026, 11, 25, 14, 30, tzinfo=UTC)
TODAY = date(2026, 11, 25)
SOURCE = TrendSource(id="mydealz-hot", kind="feed", url="https://www.mydealz.de/rss/deals", country="DE",
                     trust=Decimal("0.8"), terms_ok=True)


@pytest.mark.parametrize(
    ("text", "price", "expected"),
    [
        ("Model A --&gt; 47,65€ statt 89,95€", "47.65", "89.95"),
        ("<p>Für 29,98 € (UVP 89,95 €)</p>", "29.98", "89.95"),
        ("Lifetime für 200 € statt 499,99 €, 1 Jahr 28 € statt 139,99 €", "28", "139.99"),  # the matching product
        ("4.299 € statt 4.599 €", "4299", "4599"),
        ("für 89,99 € (UVP 299 €)", "94.98", None),  # another price than the merchant's: not paired
        ("10 € statt 9 €", "10", None),  # not higher
        ("Vergleichspreis: 300 €", "278.95", None),  # no pairing with the deal price
        (None, "10", None),
    ],
)
def test_was_price_needs_the_deal_price_next_to_a_higher_one(text: str | None, price: str, expected: str | None) -> None:
    assert was_price(text, Decimal(price)) == (None if expected is None else Decimal(expected))


def test_feed_item_fields_are_typed_at_the_boundary() -> None:
    found, _ = candidates_from_feed(FIXTURE.read_bytes(), SOURCE, NOW, TODAY)
    jeans = next(c for c in found if c.title.startswith("Made-up Jeans"))
    assert (jeans.amount, jeans.currency, jeans.shop, jeans.category) == (Decimal("47.65"), "EUR", "Example Fashion", "fashion")
    assert jeans.reference is not None and (jeans.reference.amount, jeans.reference.kind) == (Decimal("89.95"), "was_price")
    assert jeans.posted_at == datetime.fromisoformat("2026-11-25T13:45:28+01:00")  # the feed's pubDate, not fetch time
    assert jeans.hot and jeans.source["url"] == "https://www.mydealz.de/deals/made-up-jeans-1"
    light = next(c for c in found if c.title == "Made-up Bike Light")
    assert light.reference is None  # its text names another price


def picked() -> tuple[Picked, dict[str, str]]:
    settings = load_settings(ROOT / "config" / "shopperbuddy.toml", env={"OPENROUTER_API_KEY": "x"})
    found, _ = candidates_from_feed(FIXTURE.read_bytes(), SOURCE, NOW, TODAY)
    rules = TrendRules.from_settings(settings.trends, SavingThresholds(), "EUR")
    by_id = {c.id: c.title for c in found}
    result = pick(found, rules, TODAY)
    return result, {by_id[r.id]: r.result for r in result.report}


def test_hot_deals_without_old_price_are_kept_and_items_without_amount_dropped() -> None:
    result, report = picked()
    assert report["Made-up Promo Code"] == "no_amount"
    assert report["Made-up Network Switch"] == "below_floor"  # posted 6 days ago, no saving
    assert report["Made-up Hotel Weekend"] == "category"  # travel is not a household category
    assert report["Made-up Memory Card 128GB"] == "kept"
    assert len(result.cards) >= 4


def test_cards_with_an_old_price_come_first_and_carry_the_ui_fields() -> None:
    result, _ = picked()
    assert [c.to_json()["reference_amount"] is not None for c in result.cards[:3]] == [True, True, True]
    jeans = next(c.to_json() for c in result.cards if c.candidate.title.startswith("Made-up Jeans"))
    assert {k: jeans[k] for k in ("amount", "reference_amount", "reference_kind", "saving_amount", "saving_share", "shop")} == {
        "amount": "47.65", "reference_amount": "89.95", "reference_kind": "was_price",
        "saving_amount": "42.30", "saving_share": "0.47", "shop": "Example Fashion",
    }
    assert jeans["posted_at"] == "2026-11-25T13:45:28+01:00"
    assert jeans["link"] == "https://www.mydealz.de/deals/made-up-jeans-1"
    card = next(c.to_json() for c in result.cards if c.candidate.title == "Made-up Memory Card 128GB")
    assert (card["reference_amount"], card["saving_amount"], card["saving_share"]) == (None, None, None)
    assert not [r for r in card["reasons"] if r["kind"] == "saving"]
    assert card["score"]["time"] == "1.00" and card["score"]["saving"] == "0.00"
