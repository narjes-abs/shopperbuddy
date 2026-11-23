"""Page adapter: schema.org offers read from JSON-LD blocks (stdlib only).

Parsing only; the page is fetched by the polite fetcher in a refresh run, never here.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlsplit

from shopperbuddy.config import TrendSource
from shopperbuddy.trend_offer import MAX_TITLE, clean, make_candidate
from shopperbuddy.trends import Candidate

LIST_PRICE_TYPES = ("ListPrice", "StrikethroughPrice")
OFFER_FIELDS = ("price", "priceCurrency", "availability", "priceValidUntil")


class _LdCollector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[str] = []
        self._in = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":  # type: ignore[union-attr]
            self._in, self._buf = True, []

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._in:
            self.blocks.append("".join(self._buf))
            self._in = False

    def handle_data(self, data: str) -> None:
        if self._in:
            self._buf.append(data)


def json_ld_blocks(html: str) -> list[Any]:
    """Every `application/ld+json` block that is valid JSON; a broken one is skipped."""
    collector = _LdCollector()
    collector.feed(html)
    found: list[Any] = []
    for text in collector.blocks:
        try:
            found.append(json.loads(text))
        except ValueError:
            continue
    return found


def _walk(node: Any) -> list[dict[str, Any]]:
    if isinstance(node, list):
        return [d for item in node for d in _walk(item)]
    if not isinstance(node, dict):
        return []
    found = [node]
    for value in node.values():
        found.extend(_walk(value))
    return found


def _types(node: dict[str, Any]) -> list[str]:
    kind = node.get("@type", [])
    return [kind] if isinstance(kind, str) else [k for k in kind if isinstance(k, str)]


def offer_nodes(blocks: list[Any]) -> list[dict[str, Any]]:
    """The `Offer` objects of the blocks (the offers inside an `AggregateOffer` included)."""
    return [n for n in _walk(blocks) if "Offer" in _types(n)]


def _list_price_spec(offer: dict[str, Any]) -> bool:
    specs = offer.get("priceSpecification", [])
    for spec in specs if isinstance(specs, list) else [specs]:
        if isinstance(spec, dict) and any(t in str(spec.get("priceType", "")) for t in LIST_PRICE_TYPES):
            return True
    return False


def offer_fields(html: str) -> list[str]:
    """Which structured price fields the page exposes (the probe's answer), in a fixed order."""
    offers = offer_nodes(json_ld_blocks(html))
    found = [f for f in OFFER_FIELDS if any(o.get(f) not in (None, "") for o in offers)]
    if any(_list_price_spec(o) for o in offers):
        found.append("listPrice")
    return found


@dataclass(frozen=True)
class PageOffer:
    price: Decimal
    currency: str
    available: bool
    end: datetime | None = None
    list_price: Decimal | None = None
    delivery: Decimal | None = None
    code: str | None = None
    image: str | None = None
    name: str = ""
    category: str = ""
    seller: str = ""


def _decimal(value: Any) -> Decimal:
    """A positive finite number from a JSON value, else 0 (which the gate drops)."""
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        return Decimal(0)
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return Decimal(0)
    return number if number.is_finite() and number > 0 else Decimal(0)


def _end(value: Any) -> datetime | None:
    """`priceValidUntil`: a date ends at the end of that day (UTC); a date-time is taken as given."""
    if not isinstance(value, str):
        return None
    try:
        if len(value.strip()) == 10:
            return datetime.combine(date.fromisoformat(value.strip()), time(23, 59, 59), UTC)
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [] if value is None else [value]


def _list_price(offer: dict[str, Any], currency: str) -> Decimal | None:
    for spec in _as_list(offer.get("priceSpecification")):
        if isinstance(spec, dict) and any(t in str(spec.get("priceType", "")) for t in LIST_PRICE_TYPES):
            amount = _decimal(spec.get("price"))
            if amount > 0 and str(spec.get("priceCurrency", currency)).upper() == currency:
                return amount
    return None


def _delivery(offer: dict[str, Any], currency: str) -> Decimal | None:
    for details in _as_list(offer.get("shippingDetails")):
        rate = details.get("shippingRate") if isinstance(details, dict) else None
        if isinstance(rate, dict) and str(rate.get("currency", "")).upper() == currency and "value" in rate:
            value = rate["value"]
            amount = _decimal(value)
            if amount > 0 or str(value).strip() in ("0", "0.0", "0.00"):
                return amount
    return None


def _name(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("name")
    return value if isinstance(value, str) else ""


def _image(value: Any) -> str | None:
    for item in _as_list(value):
        url = item.get("url") if isinstance(item, dict) else item
        if isinstance(url, str) and url:
            return url
    return None


def read_page_offer(html: str, currency: str) -> PageOffer | None:
    """The first `Product` with an `Offer` (for an `AggregateOffer`, its first Offer in `currency`).
    Only JSON-LD is read; the visible text never gives a number."""
    for product in (n for n in _walk(json_ld_blocks(html)) if "Product" in _types(n)):
        offers = [n for n in _walk(product.get("offers")) if "Offer" in _types(n)]
        if not offers:
            continue
        offer = next((o for o in offers if str(o.get("priceCurrency", "")).upper() == currency), offers[0])
        shop_currency = str(offer.get("priceCurrency", "")).upper()
        code = next((str(product[k]) for k in sorted(product) if k.startswith("gtin") or k == "mpn"), None)
        return PageOffer(
            price=_decimal(offer.get("price")),
            currency=shop_currency,
            available=str(offer.get("availability", "")).rstrip("/").endswith("InStock"),
            end=_end(offer.get("priceValidUntil")),
            list_price=_list_price(offer, shop_currency),
            delivery=_delivery(offer, shop_currency),
            code=code,
            image=_image(product.get("image")),
            name=_name(product),
            category=_name(product.get("category")),
            seller=_name(offer.get("seller")),
        )
    return None


def page_candidate(offer: PageOffer, source: TrendSource, url: str, now: datetime, today: date) -> Candidate:
    """A page source's offer as a candidate: trust from the source entry, not a deal-feed item."""
    shop = clean(offer.seller, 40) or urlsplit(url).hostname or source.id
    return make_candidate(
        source, key=offer.code or url, title=clean(offer.name, MAX_TITLE),
        category=clean(offer.category, 80).split(">")[0].strip().casefold(), shop=shop, link=url, now=now,
        today=today, price=offer.price, currency=offer.currency, reference=offer.list_price,
        delivery=offer.delivery, available=offer.available, end=offer.end, code=offer.code, summary=None,
        blocked=False, trust=source.trust, featured=False,
    )
