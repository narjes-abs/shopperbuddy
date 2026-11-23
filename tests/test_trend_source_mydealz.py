"""UX 18: the shipped mydealz feed source, read offline from a hand-made fixture."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from shopperbuddy.config import TrendSource, load_settings
from shopperbuddy.trend_feeds import candidates_from_feed

ROOT = Path(__file__).parent.parent
FIXTURE = Path(__file__).parent / "fixtures" / "feeds" / "pepper_deals.xml"
NOW = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
TODAY = date(2026, 11, 23)
SOURCE = TrendSource(id="mydealz-hot", kind="feed", url="https://www.mydealz.de/rss/deals", country="DE",
                     trust=Decimal("0.8"), terms_ok=True)


def test_merchant_price_becomes_candidate_amount() -> None:
    found, _ = candidates_from_feed(FIXTURE.read_bytes(), SOURCE, NOW, TODAY)
    by_title = {c.title: c for c in found}
    glass = by_title["Made-up Glass Set (2 pieces)"]
    assert (glass.amount, glass.currency, glass.available) == (Decimal("18.98"), "EUR", True)
    assert by_title["Made-up Lamp"].amount == Decimal("1249.00")  # thousands dot, decimal comma
    assert by_title["Made-up Voucher Talk (no price)"].amount == Decimal(0)  # no price: the gate drops it


def test_shipped_config_has_one_mydealz_source() -> None:
    sources = load_settings(ROOT / "config" / "shopperbuddy.toml", env={"OPENROUTER_API_KEY": "x"}).trends.sources
    assert [(s.id, s.url, s.terms_ok, s.images_ok) for s in sources] == [
        ("mydealz-hot", "https://www.mydealz.de/rss/deals", True, False)
    ]


def test_probe_counts_merchant_price_field() -> None:
    from shopperbuddy.trend_feeds import feed_price_fields

    assert feed_price_fields(FIXTURE.read_bytes()) == ["merchant_price"]
