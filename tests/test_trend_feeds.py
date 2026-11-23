"""UX 19 (seams 2, 4, 5, 6): the feed adapter. Every fetch goes through httpx.MockTransport."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from shopperbuddy.config import TrendSettings, TrendSource
from shopperbuddy.fetching import PoliteFetcher
from shopperbuddy.trend_feeds import LiveSource
from shopperbuddy.trends import Candidate, Picked, TrendRules, pick

NOW = datetime(2026, 11, 21, 9, 30, tzinfo=UTC)
TODAY = date(2026, 11, 21)
FEEDS = Path(__file__).parent / "fixtures" / "feeds"
HOUSEHOLD = ("electronics", "home")
UA = "TestAgent/1.0 (+https://example.com/x)"


def source(id: str = "a", trust: str = "0.6", terms_ok: bool = True) -> TrendSource:
    return TrendSource(id=id, kind="feed", url=f"https://{id}.test/feed.xml", country="DE",
                       trust=Decimal(trust), terms_ok=terms_ok)


def feed_source(sources: list[TrendSource], bodies: Mapping[str, bytes | str | httpx.Response]) -> tuple[LiveSource, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = bodies.get(str(request.url))
        if body is None:
            return httpx.Response(404)
        if isinstance(body, httpx.Response):
            return body
        return httpx.Response(200, content=body if isinstance(body, bytes) else body.encode())

    trends = TrendSettings(user_agent=UA, min_interval_s=0, sources=tuple(sources), household_categories=HOUSEHOLD)

    def factory() -> PoliteFetcher:
        return PoliteFetcher(trends, httpx.MockTransport(handle), lambda: 0.0, lambda s: None)

    return LiveSource(trends, factory, "EUR"), seen


def read(src: LiveSource) -> list[Candidate]:
    return asyncio.run(src.candidates(NOW, TODAY))


def picked(candidates: list[Candidate]) -> Picked:
    return pick(candidates, TrendRules(household_categories=HOUSEHOLD), TODAY)


def a_feed() -> bytes:
    return (FEEDS / "deals_a.xml").read_bytes()


def item_xml(n: int, day: int = 21, price: str = "299.00 EUR", sale: str = "249.00 EUR", extra: str = "") -> str:
    return (
        f"<item><title>Item {n}</title><link>https://shop-a.test/p/{n}</link>"
        f"<pubDate>Sat, {day:02d} Nov 2026 08:{n % 60:02d}:00 +0000</pubDate>"
        f"<g:price>{price}</g:price><g:sale_price>{sale}</g:sale_price><g:availability>in_stock</g:availability>"
        f"<g:gtin>{n:013d}</g:gtin><g:product_type>Electronics</g:product_type>{extra}</item>"
    )


def feed_of(items: list[str], title: str = "Deals A") -> str:
    return ('<?xml version="1.0"?><rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel>'
            f"<title>{title}</title>" + "".join(items) + "</channel></rss>")


def one(candidates: list[Candidate], code: str) -> Candidate:
    return next(c for c in candidates if c.product_code == code)


def test_a_deal_feed_item_becomes_a_card_with_saving_50_and_score_045() -> None:
    src, _ = feed_source([source()], {"https://a.test/feed.xml": a_feed()})
    result = picked(read(src))
    assert [c.candidate.product_code for c in result.cards] == ["0000000000011"]
    card = result.cards[0].to_json()
    assert card["reasons"][0] == {"kind": "saving", "amount": "50.00", "against": "list_price"}
    assert (card["score"]["total"], card["amount"], card["amount_label"]) == ("0.45", "249.00", "offer_price")
    assert (card["sample"], card["kind"], card["target"]["kind"], card["shop"]) == (False, "offer", "trend", "Deals A")
    assert card["title"] == "Kopfhoerer X Pro" and card["category"] == "electronics"


def test_each_failing_item_has_its_reason_in_the_run_report() -> None:
    src, _ = feed_source([source()], {"https://a.test/feed.xml": a_feed()})
    result = picked(read(src))
    reasons = {line.id.rsplit(":", 1)[0]: line.result for line in result.report}
    by_code = {c.product_code: c for c in read(src)}
    got = {code: next(r.result for r in result.report if r.id == c.id) for code, c in by_code.items()}
    assert got == {
        "0000000000011": "kept", "0000000000012": "no_reference_price", "0000000000013": "currency",
        "0000000000014": "out_of_stock", "0000000000015": "ended",
    }
    assert reasons


def test_delivery_makes_a_total_cost_and_keeps_the_saving() -> None:
    ship = "<g:shipping><g:country>DE</g:country><g:price>4.90 EUR</g:price></g:shipping>"
    src, _ = feed_source([source()], {"https://a.test/feed.xml": feed_of([item_xml(1, extra=ship)])})
    card = picked(read(src)).cards[0].to_json()
    assert (card["amount"], card["amount_label"], card["reasons"][0]["amount"]) == ("253.90", "total_cost", "50.00")


def test_expiry_is_the_earlier_of_the_end_date_and_24_hours() -> None:
    soon = "<g:sale_price_effective_date>2026-11-20T00:00+0000/2026-11-21T18:00+0000</g:sale_price_effective_date>"
    src, _ = feed_source([source()], {"https://a.test/feed.xml": feed_of([item_xml(1, extra=soon), item_xml(2)])})
    candidates = read(src)
    assert one(candidates, f"{1:013d}").expires_at == datetime(2026, 11, 21, 18, 0, tzinfo=UTC)
    assert one(candidates, f"{2:013d}").expires_at == datetime(2026, 11, 22, 9, 30, tzinfo=UTC)
    assert one(candidates, f"{1:013d}").ends_on == date(2026, 11, 21)


def test_an_entity_body_is_refused_and_the_source_is_skipped() -> None:
    evil = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x "boom">]><rss><channel><item><title>&x;</title></item></channel></rss>'
    src, _ = feed_source([source("a"), source("b")], {"https://a.test/feed.xml": evil, "https://b.test/feed.xml": a_feed()})
    candidates = read(src)
    assert {"id": "source:a", "result": "unsafe_feed"} in src.report
    assert len(candidates) == 5  # the other source is still read


def test_a_feed_of_50_items_gives_40_candidates_and_40_gives_40() -> None:
    for count, expected in ((50, 40), (41, 40), (40, 40), (3, 3), (0, 0)):
        src, _ = feed_source([source()], {"https://a.test/feed.xml": feed_of([item_xml(n) for n in range(count)])})
        assert len(read(src)) == expected


def test_the_40_newest_items_are_kept() -> None:
    items = [item_xml(n, day=1 + n % 20) for n in range(45)]
    src, _ = feed_source([source()], {"https://a.test/feed.xml": feed_of(items)})
    kept = {c.product_code for c in read(src)}
    newest = {f"{n:013d}" for n in sorted(range(45), key=lambda n: (1 + n % 20, n), reverse=True)[:40]}
    assert kept == newest


def test_ten_feeds_per_run() -> None:
    sources = [source(f"f{n}") for n in range(12)]
    src, seen = feed_source(sources, {f"https://f{n}.test/feed.xml": feed_of([item_xml(n)]) for n in range(12)})
    read(src)
    assert len({r.url.host for r in seen if r.url.path == "/feed.xml"}) == 10


def test_two_sources_with_one_product_code_keep_the_more_trusted() -> None:
    low, _ = feed_source([source("a", "0.6")], {"https://a.test/feed.xml": feed_of([item_xml(7)])})
    high, _ = feed_source([source("b", "0.8")], {"https://b.test/feed.xml": feed_of([item_xml(7, sale="259.00 EUR")])})
    result = picked(read(low) + read(high))
    assert [c.candidate.source["id"] for c in result.cards] == ["b"]


def test_feed_text_is_cleaned_and_cut() -> None:
    long = "&lt;b&gt;Very&lt;/b&gt;   long\n title " + "word " * 40
    src, _ = feed_source([source()], {"https://a.test/feed.xml": feed_of([item_xml(1).replace("Item 1", long)])})
    title = read(src)[0].title
    assert len(title) <= 80 and "<" not in title and "  " not in title and "\n" not in title


def test_blocked_content_and_other_categories_are_dropped() -> None:
    adult = item_xml(1, extra="<g:adult>yes</g:adult>")
    other = item_xml(2).replace("Electronics", "Pets")
    src, _ = feed_source([source()], {"https://a.test/feed.xml": feed_of([adult, other, item_xml(3)])})
    result = picked(read(src))
    assert [c.candidate.product_code for c in result.cards] == [f"{3:013d}"]
    assert {line.result for line in result.report} == {"blocked_content", "category", "kept"}


def test_a_source_without_terms_ok_is_reported_and_not_requested() -> None:
    src, seen = feed_source([source(terms_ok=False)], {"https://a.test/feed.xml": a_feed()})
    assert read(src) == [] and seen == []
    assert {"id": "source:a", "result": "terms_not_ok"} in src.report


def test_a_broken_body_never_raises() -> None:
    src, _ = feed_source([source()], {"https://a.test/feed.xml": "<rss><channel>"})
    assert read(src) == [] and {"id": "source:a", "result": "bad_feed"} in src.report


@pytest.mark.parametrize("price", ["", "abc EUR", "-5.00 EUR", "0.00 EUR", "NaN EUR", "249.00"])
def test_an_unreadable_price_gives_no_amount(price: str) -> None:
    src, _ = feed_source([source()], {"https://a.test/feed.xml": feed_of([item_xml(1, sale=price)])})
    result = picked(read(src))
    assert result.cards == () and result.report[0].result in ("no_amount", "currency")
