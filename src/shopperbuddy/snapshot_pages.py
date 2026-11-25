"""Snapshot page parsers: each source's page, read by code down to the few fields the snapshot keeps.

One parser per page format (the source's `kind`). A parser returns None when the page is not the
format it knows (a consent, challenge or error page served with status 200), so a run can say
"page not recognised" instead of "0 kept". No page text reaches a model.
"""
from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

from shopperbuddy.trend_feeds import _fields, _item_date, _link, _local, _merchant_money, _text, parse_xml
from shopperbuddy.trend_offer import clean

MAX_FULL_TITLE = 400
MAX_ITEMS_PER_PAGE = 40
MAX_RATES_PER_PAGE = 1000
CHECK24_PRODUCT_HOST = "preisvergleich.check24.de"
# The thread cards of a Pepper search page (mydealz): one JSON blob per card in `data-vue3`.
_VUE_BLOB = re.compile(r"data-vue3='([^']*)'")
# Next.js pages stream their data as JSON string chunks.
_NEXT_CHUNK = re.compile(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>', re.S)
_TCB_CARD = re.compile(
    r'<a href="(/[^"]+)" class="cat-result">.*?cat-result-info__name">([^<]*)<.*?cat-result-info__rate">([^<]*)<', re.S
)


@dataclass(frozen=True)
class Listing:
    """One offer as a source shows it, before it is judged."""

    title: str  # the full title: markers often sit at its end
    price: Decimal  # 0 when the source gives none
    currency: str
    shop: str
    shipping: Decimal | None  # None: the source does not say
    published: datetime | None
    link: str
    expired: bool = False
    local: bool = False
    delivery_days: int | None = None  # the longest stated delivery time, if any


@dataclass(frozen=True)
class Rate:
    """One shop's cashback or points rate as a portal states it (see `catalog.CashbackRate`)."""

    shop: str
    unit: str
    value: Decimal | None
    up_to: bool
    text: str
    link: str


def _unescape(text: str) -> str:
    """mydealz escapes merchant names twice (`C&amp;amp;A`); decode until nothing changes."""
    for _ in range(3):
        text, before = html.unescape(text), text
        if text == before:
            break
    return " ".join(text.split())


def _number(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number >= 0 else None


def _table(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, dict) else {}


def _json_after(text: str, marker: str) -> Any:
    """The JSON value that follows `marker` in `text`, or None."""
    at = text.find(marker)
    if at < 0:
        return None
    try:
        value, _ = json.JSONDecoder().raw_decode(text, at + len(marker))
    except ValueError:
        return None
    return value


def _next_data(body: bytes) -> str:
    text = body.decode("utf-8", errors="replace")
    parts = []
    for chunk in _NEXT_CHUNK.findall(text):
        try:
            parts.append(json.loads(f'"{chunk}"'))
        except ValueError:
            continue
    return "".join(parts)


def listings_from_feed(body: bytes) -> list[Listing]:
    """The items of an RSS or Atom deal feed with a `pepper:merchant` price (ValueError: not a feed)."""
    found: list[Listing] = []
    for item in parse_xml(body).iter():
        if _local(item.tag) != "item":
            continue
        fields = _fields(item)
        merchant = fields.get("merchant")
        price, currency = _merchant_money(fields)
        found.append(Listing(
            title=clean(_text(fields, "title"), MAX_FULL_TITLE), price=price, currency=currency,
            shop=_unescape(merchant.get("name", "")) if merchant is not None else "", shipping=None,
            published=_item_date(fields), link=_link(fields),
        ))
    return found[:MAX_ITEMS_PER_PAGE]


def _thread_listing(thread: Mapping[str, Any]) -> Listing:
    shipping = _table(thread.get("shipping"))
    cost = _number(shipping.get("price"))
    # isFree 1 is free shipping; isFree 0 with a price is that price; anything else is not stated.
    known = Decimal(0) if shipping.get("isFree") == 1 else cost if shipping.get("isFree") == 0 and cost else None
    merchant = _table(thread.get("merchant"))
    stamp = thread.get("publishedAt")
    published = datetime.fromtimestamp(stamp, UTC) if isinstance(stamp, int) and not isinstance(stamp, bool) else None
    return Listing(
        title=clean(str(thread.get("title") or ""), MAX_FULL_TITLE), price=_number(thread.get("price")) or Decimal(0),
        currency="EUR",  # a mydealz.de price is in euro; the card carries no currency field
        shop=_unescape(str(merchant.get("merchantName") or "")), shipping=known, published=published,
        link=str(thread.get("shareableLink") or ""), expired=bool(thread.get("isExpired") or thread.get("isGone")),
        local=bool(thread.get("isLocal")),
    )


def pepper_search(body: bytes) -> list[Listing] | None:
    """The deal cards of a Pepper (mydealz) search page; a blob that is not a card is skipped."""
    blobs = _VUE_BLOB.findall(body.decode("utf-8", errors="replace"))
    if not blobs:
        return None
    found: list[Listing] = []
    for blob in blobs:
        try:
            data = json.loads(html.unescape(blob))
        except ValueError:
            continue
        props = data.get("props") if isinstance(data, dict) and data.get("name") == "ThreadMainListItemNormalizer" else None
        thread = props.get("thread") if isinstance(props, dict) else None
        if isinstance(thread, dict):
            found.append(_thread_listing(thread))
    return found[:MAX_ITEMS_PER_PAGE]


def check24_results(body: bytes) -> list[tuple[str, str, Decimal | None]] | None:
    """A CHECK24 search page's products: (title, product page url, lowest price). The url comes from the
    redirect's `url=` parameter, without its query, so no tracking or clickout link is kept."""
    items = _json_after(body.decode("utf-8", errors="replace"), '"items":')
    if not isinstance(items, list):
        return None
    found: list[tuple[str, str, Decimal | None]] = []
    for item in items[:MAX_ITEMS_PER_PAGE]:
        if not isinstance(item, dict) or item.get("type") != "product":
            continue
        target = parse_qs(urlsplit(str(item.get("link") or "")).query).get("url", [""])[0]
        parts = urlsplit(target)
        if parts.scheme == "https" and parts.hostname == CHECK24_PRODUCT_HOST and parts.path.startswith("/ul/"):
            lowest = _number(_table(item.get("price")).get("min"))
            found.append((clean(str(item.get("title") or ""), MAX_FULL_TITLE), f"https://{parts.hostname}{parts.path}", lowest))
    return found


def check24_offers(body: bytes, title: str, link: str, fetched: datetime) -> list[Listing] | None:
    """A CHECK24 product page's offers: shop, price, shipping and delivery days; used ones are left out.
    The price date is the fetch date: the page is the shop list of that moment."""
    data = _next_data(body)
    at = data.find('"offers":[{"id"')  # the shop list, not the JSON-LD AggregateOffer
    offers = _json_after(data[at:], '"offers":') if at >= 0 else None
    if not isinstance(offers, list):
        return None
    found: list[Listing] = []
    for offer in offers[:MAX_ITEMS_PER_PAGE]:
        if not isinstance(offer, dict) or offer.get("usedCondition"):
            continue
        days = offer.get("deliveryMaxDays")
        found.append(Listing(
            title=title, price=_number(offer.get("price")) or Decimal(0), currency="EUR",
            shop=_unescape(str(offer.get("shopName") or "")), shipping=_number(offer.get("deliveryCosts")),
            published=fetched, link=link,
            delivery_days=days if isinstance(days, int) and not isinstance(days, bool) and 0 <= days <= 60 else None,
        ))
    return found


def _amount(text: str) -> Decimal | None:
    """German or plain amounts: "1,5", "2.5", "1.000" (a thousands dot)."""
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", text):
        text = text.replace(".", "")
    elif "," in text:
        text = text.replace(".", "").replace(",", ".")
    return _number(text)


_N = r"(\d+(?:[.,]\d+)*)"


def parse_rate(text: str) -> tuple[str, Decimal | None, bool]:
    """A stated rate as (unit, value, up_to): "Bis zu 6% Cashback" is ("percent", 6, True),
    "1 °P pro 2 €" is ("points_per_eur", 0.5, False), "Viele Extra-Punkte" is ("other", None, False)."""
    text = " ".join(html.unescape(text).split())
    up_to = bool(re.match(r"bis zu\b", text, re.IGNORECASE))
    if m := re.search(_N + r"\s*°P\s*pro\s*" + _N + r"\s*€", text):
        points, euros = _amount(m.group(1)), _amount(m.group(2))
        if points is not None and euros:
            return "points_per_eur", (points / euros).normalize(), up_to
    for unit, pattern in (("points", r"\s*°P\b"), ("percent", r"\s*%"), ("eur", r"\s*€")):
        if m := re.search(_N + pattern, text):
            return unit, _amount(m.group(1)), up_to
    return "other", None, up_to


def topcashback_rates(body: bytes, page_url: str) -> list[Rate] | None:
    """The shop cards of a TopCashback category page: name and rate, linked to the shop's page."""
    cards = _TCB_CARD.findall(body.decode("utf-8", errors="replace"))
    if not cards:
        return None
    found = []
    for href, name, stated in cards[:MAX_RATES_PER_PAGE]:
        text = " ".join(html.unescape(stated).split())
        unit, value, up_to = parse_rate(text)
        found.append(Rate(_unescape(name), unit, value, up_to, text, urljoin(page_url, href)))
    return found


def payback_rates(body: bytes, page_url: str) -> list[Rate] | None:
    """The PAYBACK online shop list: shop name and its points rate ("1 °P pro 2 €")."""
    shops = _json_after(_next_data(body), '"initialShops":')
    if not isinstance(shops, list):
        return None
    found = []
    for shop in shops[:MAX_RATES_PER_PAGE]:
        if not isinstance(shop, dict) or not shop.get("partnerDisplayName"):
            continue
        text = " ".join(str(shop.get("incentivationHeadline") or "").split())
        unit, value, up_to = parse_rate(text)
        found.append(Rate(_unescape(str(shop["partnerDisplayName"])), unit, value, up_to, text, page_url))
    return found
