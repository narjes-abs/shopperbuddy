"""UX 20 (seams 2, 4, 6): the page adapter and the feed items that follow their link to a shop page.
Every fetch goes through httpx.MockTransport; fixtures are written by hand on .test hosts."""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import httpx
from test_trend_feeds import NOW, TODAY, feed_of, feed_source, item_xml, picked, read

from shopperbuddy.config import TrendSource
from shopperbuddy.trend_pages import json_ld_blocks, read_page_offer

PAGES = Path(__file__).parent / "fixtures" / "pages"
PAGE_URL = "https://shop-p.test/p/1"


def html(name: str) -> str:
    return (PAGES / name).read_text()


def page_source(trust: str = "1.0") -> TrendSource:
    return TrendSource("p", "page", PAGE_URL, "DE", Decimal(trust), terms_ok=True, link_hosts=("shop-p.test",))


def feed_following(**kwargs: object) -> TrendSource:
    return TrendSource("a", "feed", "https://a.test/feed.xml", "DE", Decimal("0.6"), terms_ok=True,
                       link_hosts=("shop-p.test",))


def linked(n: int, host: str = "shop-p.test") -> str:
    return item_xml(n).replace("https://shop-a.test/p/", f"https://{host}/p/")


def test_a_shop_page_with_price_59_and_list_price_79_scores_060() -> None:
    src, _ = feed_source([page_source()], {PAGE_URL: html("shop_offer.html")})
    result = picked(read(src))
    card = result.cards[0].to_json()
    assert (card["score"]["total"], card["amount"], card["reasons"][0]["amount"]) == ("0.60", "59.00", "20.00")
    assert (card["shop"], card["category"], card["sample"]) == ("Shop P", "electronics", False)
    assert card["score"]["trust"] == "1.00" and card["score"]["featured"] == "0.00"


def test_a_deal_feed_item_takes_the_price_of_its_shop_page_at_trust_08() -> None:
    feed = feed_of([linked(1)])  # the feed's own prices are 299.00 and 249.00
    src, _ = feed_source([feed_following()], {"https://a.test/feed.xml": feed, PAGE_URL: html("shop_offer.html")})
    card = picked(read(src)).cards[0].to_json()
    assert (card["amount"], card["score"]["total"], card["score"]["trust"]) == ("59.00", "0.60", "0.80")
    assert card["reasons"][0]["amount"] == "20.00" and card["title"] == "Item 1"


def test_a_feed_without_link_hosts_keeps_its_own_price() -> None:
    plain = TrendSource("a", "feed", "https://a.test/feed.xml", "DE", Decimal("0.6"), terms_ok=True)
    src, seen = feed_source([plain], {"https://a.test/feed.xml": feed_of([linked(1)])})
    assert picked(read(src)).cards[0].to_json()["amount"] == "249.00"
    assert [r.url.path for r in seen if r.url.host == "shop-p.test"] == []


def test_a_page_with_a_price_and_no_list_price_gives_no_card() -> None:
    src, _ = feed_source([page_source()], {PAGE_URL: html("shop_no_list.html")})
    result = picked(read(src))
    assert result.cards == () and result.report[0].result == "no_reference_price"


def test_an_out_of_stock_page_gives_no_card() -> None:
    src, _ = feed_source([page_source()], {PAGE_URL: html("shop_out_of_stock.html")})
    result = picked(read(src))
    assert result.cards == () and result.report[0].result == "out_of_stock"


def test_a_page_without_an_offer_is_reported() -> None:
    src, _ = feed_source([page_source()], {PAGE_URL: "<html><body>Price: 59 EUR</body></html>"})
    assert read(src) == [] and {"id": "source:p", "result": "no_offer"} in src.report


def test_a_link_to_a_host_off_the_list_is_not_fetched() -> None:
    feed = feed_of([linked(1, "evil.test")])
    src, seen = feed_source([feed_following()], {"https://a.test/feed.xml": feed})
    assert read(src) == []
    assert all(r.url.host != "evil.test" for r in seen)
    assert any(line["result"] == "link_host_not_allowed" for line in src.report)


def redirect(to: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": to})


def test_a_redirect_off_the_list_is_not_followed() -> None:
    feed = feed_of([linked(1)])
    routes: dict[str, bytes | str | httpx.Response] = {"https://a.test/feed.xml": feed, PAGE_URL: redirect("https://evil.test/x")}
    src, seen = feed_source([feed_following()], routes)
    assert read(src) == []
    assert all(r.url.host != "evil.test" for r in seen) and any(line["result"] == "redirect_host" for line in src.report)


def test_three_redirects_are_followed_and_a_fourth_is_not() -> None:
    def chain(hops: int) -> dict[str, bytes | str | httpx.Response]:
        routes: dict[str, bytes | str | httpx.Response] = {"https://a.test/feed.xml": feed_of([linked(1)])}
        urls = [PAGE_URL] + [f"https://shop-p.test/hop{n}" for n in range(1, hops + 1)]
        for here, there in zip(urls, urls[1:], strict=False):
            routes[here] = redirect(there)
        routes[urls[-1]] = html("shop_offer.html")
        return routes

    ok, _ = feed_source([feed_following()], chain(3))
    assert len(read(ok)) == 1
    bad, _ = feed_source([feed_following()], chain(4))
    assert read(bad) == [] and any(line["result"] == "too_many_redirects" for line in bad.report)


def test_a_body_over_one_megabyte_drops_that_candidate_and_the_run_goes_on() -> None:
    def pad(n: int) -> str:
        return html("shop_offer.html").ljust(n)

    feed = feed_of([linked(1), linked(2)])
    routes = {"https://a.test/feed.xml": feed, PAGE_URL: pad(1048577), "https://shop-p.test/p/2": pad(1048576)}
    src, _ = feed_source([feed_following()], routes)
    found = read(src)
    assert [c.title for c in found] == ["Item 2"]
    assert any(line["result"] == "too_large" for line in src.report)


def test_seventy_page_links_make_at_most_sixty_page_requests() -> None:
    feeds = [TrendSource(f"f{k}", "feed", f"https://f{k}.test/feed.xml", "DE", Decimal("0.6"), terms_ok=True,
                         link_hosts=("shop-p.test",)) for k in range(2)]
    routes: dict[str, bytes | str | httpx.Response] = {}
    for k in range(2):
        routes[f"https://f{k}.test/feed.xml"] = feed_of([linked(k * 100 + n) for n in range(35)])
        routes.update({f"https://shop-p.test/p/{k * 100 + n}": html("shop_offer.html") for n in range(35)})
    src, seen = feed_source(feeds, routes)
    read(src)
    pages = [r for r in seen if r.url.host == "shop-p.test" and r.url.path.startswith("/p/")]
    assert 0 < len(pages) <= 60
    assert any(line["result"] == "run_limit" for line in src.report)


def test_a_page_with_two_json_ld_blocks_one_broken_reads_the_valid_one() -> None:
    assert len(json_ld_blocks(html("shop_two_blocks.html"))) == 1
    offer = read_page_offer(html("shop_two_blocks.html"), "EUR")
    assert offer is not None and offer.price == Decimal("59.00")


def test_the_offer_fields_are_read_from_the_page() -> None:
    offer = read_page_offer(html("shop_offer.html"), "EUR")
    assert offer is not None
    assert (offer.price, offer.currency, offer.available, offer.list_price) == (Decimal("59.00"), "EUR", True, Decimal("79.00"))
    assert (offer.code, offer.image, offer.seller) == ("0000000000021", "https://cdn.shop-p.test/x.jpg", "Shop P")
    assert offer.end == datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC)


def test_an_aggregate_offer_gives_its_first_offer_in_the_shoppers_currency() -> None:
    page = ('<script type="application/ld+json">{"@type": "Product", "name": "X", "offers": {"@type": "AggregateOffer", '
            '"offers": [{"@type": "Offer", "price": "9.00", "priceCurrency": "USD", "availability": "InStock"}, '
            '{"@type": "Offer", "price": "8.00", "priceCurrency": "EUR", "availability": "InStock"}]}}</script>')
    offer = read_page_offer(page, "EUR")
    assert offer is not None and (offer.price, offer.currency) == (Decimal("8.00"), "EUR")


def test_delivery_from_shipping_details_makes_a_total_cost() -> None:
    ship = ', "shippingDetails": {"@type": "OfferShippingDetails", "shippingRate": {"@type": "MonetaryAmount", "value": "4.90", "currency": "EUR"}}'
    page = html("shop_offer.html").replace('"priceSpecification"', ship.lstrip(", ") + ', "priceSpecification"')
    src, _ = feed_source([page_source()], {PAGE_URL: page})
    card = picked(read(src)).cards[0].to_json()
    assert (card["amount"], card["amount_label"], card["reasons"][0]["amount"]) == ("63.90", "total_cost", "20.00")


def test_a_page_without_a_product_offer_reads_none() -> None:
    assert read_page_offer("<html></html>", "EUR") is None
    assert read_page_offer('<script type="application/ld+json">{"@type": "Product", "name": "X"}</script>', "EUR") is None


def test_expiry_of_a_date_only_end_is_the_end_of_that_day_or_24_hours() -> None:
    src, _ = feed_source([page_source()], {PAGE_URL: html("shop_offer.html")})
    card = read(src)[0]
    assert card.ends_on == date(2026, 12, 31) and card.expires_at == datetime(2026, 11, 22, 9, 30, tzinfo=UTC)
    assert NOW.date() == TODAY
