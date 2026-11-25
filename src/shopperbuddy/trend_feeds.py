"""Feed adapter: RSS or Atom items with structured product fields (stdlib XML only).

Prices come from the structured fields (`g:price`, `g:sale_price`, `g:shipping`, `pepper:merchant`);
a title never gives one. One narrow exception (ADR 0005, 2026-11-25): a deal feed's old price is read
by code from its description, only as "<deal price> statt <old price>" or "<deal price> (UVP <old
price>)" where the deal price equals the structured merchant price and the old price is higher.
The saving is computed by the pricing module, never here. Feed text is data: cleaned, cut, and
never placed in a prompt. Fetching happens in a refresh run only.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from functools import partial
from datetime import UTC, date, datetime
from urllib.parse import urlsplit
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Protocol
from xml.etree import ElementTree

from shopperbuddy.config import TrendSettings, TrendSource
from shopperbuddy.trend_offer import MAX_SUMMARY, MAX_TITLE, clean, make_candidate, offer_id
from shopperbuddy.trend_pages import PageOffer, page_candidate, read_page_offer
from shopperbuddy.trends import Candidate

if TYPE_CHECKING:
    from shopperbuddy.fetching import FetchResult

MAX_ITEMS_PER_FEED = 40
MAX_FEEDS_PER_RUN = 10
FOLLOWED_TRUST = Decimal("0.8")  # a deal-feed item whose price was read on its shop page
FEED_PRICE_FIELDS = ("price", "sale_price", "availability", "sale_price_effective_date", "merchant_price")
_UNSAFE = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_MONEY = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]{3})\s*$")
_EURO = r"(\d{1,3}(?:\.\d{3})+|\d+)(?:,(\d{1,2}))?\s*(?:€|EUR\b|Euro\b)"
_WAS_PRICE = (
    re.compile(_EURO + r"\s*statt\s*(?:UVP\s*|PVG\s*)?(?:von\s*)?" + _EURO, re.IGNORECASE),
    re.compile(_EURO + r"\s*\(\s*(?:UVP|PVG|statt)\s*:?\s*" + _EURO + r"\s*\)", re.IGNORECASE),
)
WAS_PRICE_TEXT = 4000  # characters of the description searched for an old price
# A deal feed's own category (pepper sites, German) as a household category of `[trends]`.
PEPPER_CATEGORIES = {
    "elektronik": "electronics",
    "lebensmittel & haushalt": "groceries",
    "home & living": "home",
    "garten & baumarkt": "home",
    "telefon- & internet-verträge": "mobile",
    "gaming": "electronics",
    "fashion & accessoires": "fashion",
    "sport & outdoor": "sport",
    "family & kids": "family",
    "beauty & gesundheit": "drugstore",
    "dienstleistungen & verträge": "services",
}


class UnsafeFeed(ValueError):
    """The body holds a DOCTYPE or ENTITY declaration; it is refused before parsing."""


def parse_xml(body: bytes) -> ElementTree.Element:
    if _UNSAFE.search(body):
        raise UnsafeFeed("DOCTYPE or ENTITY in the body")
    try:
        return ElementTree.fromstring(body)
    except ElementTree.ParseError as error:
        raise ValueError(f"not XML: {error}") from None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def feed_price_fields(body: bytes) -> list[str]:
    """Which structured price fields the feed items carry (the probe's answer), in a fixed order."""
    root = parse_xml(body)
    names = {_local(child.tag) for item in root.iter() if _local(item.tag) in ("item", "entry") for child in item}
    if any(_merchant_money(_fields(i))[0] > 0 for i in root.iter() if _local(i.tag) in ("item", "entry")):
        names.add("merchant_price")
    return [f for f in FEED_PRICE_FIELDS if f in names]


def _money(text: str | None) -> tuple[Decimal, str]:
    """`249.00 EUR` gives (249.00, "EUR"); anything else gives (0, ""), which the gate drops."""
    found = _MONEY.match(text or "")
    if not found:
        return Decimal(0), ""
    try:
        amount = Decimal(found.group(1))
    except InvalidOperation:  # pragma: no cover - the pattern allows digits only
        return Decimal(0), ""
    return amount, found.group(2).upper()


def _euro(whole: str, cents: str | None) -> Decimal:
    return Decimal(whole.replace(".", "") + "." + (cents or "0"))


def _merchant_money(fields: dict[str, ElementTree.Element]) -> tuple[Decimal, str]:
    """`<pepper:merchant price="1.249,00€"/>` gives (1249.00, "EUR"); anything else gives (0, "")."""
    element = fields.get("merchant")
    found = re.fullmatch(r"\s*(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{1,2}))?\s*€\s*", "" if element is None else element.get("price", ""))
    if not found:
        return Decimal(0), ""
    return _euro(found.group(1), found.group(2)), "EUR"


def was_price(description: str | None, price: Decimal) -> Decimal | None:
    """The old price a deal post names next to its deal price, or None.

    Only "<price> statt <old>" or "<price> (UVP <old>)", where <price> equals `price` (the
    structured merchant price) and <old> is higher. A post listing several products names the
    old price of the one whose deal price matches; anything else gives None.
    """
    if price <= 0:
        return None
    text = clean(description, WAS_PRICE_TEXT)
    for pattern in _WAS_PRICE:
        for found in pattern.finditer(text):
            new, old = _euro(found.group(1), found.group(2)), _euro(found.group(3), found.group(4))
            if new == price and old > price:
                return old
    return None


def _datetime(text: str | None) -> datetime | None:
    try:
        parsed = datetime.fromisoformat((text or "").strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _item_date(fields: dict[str, ElementTree.Element]) -> datetime | None:
    for key in ("pubDate", "published", "updated"):
        text = (fields[key].text or "").strip() if key in fields else ""
        if text:
            try:
                return parsedate_to_datetime(text)
            except (TypeError, ValueError):
                return _datetime(text)
    return None


def _fields(item: ElementTree.Element) -> dict[str, ElementTree.Element]:
    found: dict[str, ElementTree.Element] = {}
    for child in item:
        found.setdefault(_local(child.tag), child)
    return found


def _text(fields: dict[str, ElementTree.Element], key: str) -> str | None:
    element = fields.get(key)
    return None if element is None else element.text


def _link(fields: dict[str, ElementTree.Element]) -> str:
    element = fields.get("link")
    if element is None:
        return ""
    return (element.get("href") or element.text or "").strip()


def _delivery(fields: dict[str, ElementTree.Element], currency: str) -> Decimal | None:
    shipping = fields.get("shipping")
    if shipping is None:
        return None
    price = next((c for c in shipping if _local(c.tag) == "price"), None)
    amount, cur = _money(None if price is None else price.text)
    return amount if cur == currency and amount >= 0 and price is not None else None


def _in_stock(value: str | None) -> bool:
    # Only an explicit "in stock" is verified: a missing field is not.
    return (value or "").strip().lower().replace(" ", "_") == "in_stock"


def candidates_from_feed(
    body: bytes, source: TrendSource, now: datetime, today: date,
    follow: Callable[[str], PageOffer | str] | None = None,
) -> tuple[list[Candidate], list[dict[str, str]]]:
    """Candidates of the 40 newest items, and a report line for each item dropped before the picker.

    With `follow`, an item's own price is not used: the page behind its link is read (`follow` gets
    the link and returns the page's offer, or the reason it could not be read). Raises `UnsafeFeed`
    or `ValueError` for a bad body.
    """
    root = parse_xml(body)
    channel_title = next((c.text for c in root.iter() if _local(c.tag) == "title"), None)
    shop = clean(channel_title, 40) or source.id
    items = [_fields(i) for i in root.iter() if _local(i.tag) in ("item", "entry")]
    dated = [(_item_date(f), n, f) for n, f in enumerate(items)]
    if dated and all(d is not None for d, _, _ in dated):
        dated.sort(key=lambda t: (t[0], t[1]), reverse=True)
    found: list[Candidate] = []
    dropped: list[dict[str, str]] = []
    for _, _, fields in dated[:MAX_ITEMS_PER_FEED]:
        if follow is None:
            found.append(_candidate(fields, source, shop, now, today))
            continue
        key = (_text(fields, "gtin") or _text(fields, "mpn") or "").strip() or _link(fields) or clean(_text(fields, "title"), MAX_TITLE)
        page = follow(_link(fields))
        if isinstance(page, str):
            dropped.append({"id": offer_id(source.id, key), "result": page})
        else:
            found.append(_candidate(fields, source, shop, now, today, page))
    return found, dropped


def _candidate(
    fields: dict[str, ElementTree.Element], source: TrendSource, shop: str, now: datetime, today: date,
    page: PageOffer | None = None,
) -> Candidate:
    link = _link(fields)
    title = clean(_text(fields, "title"), MAX_TITLE)
    category = clean(_text(fields, "product_type"), 80).split(">")[0].strip().casefold()
    code = (_text(fields, "gtin") or _text(fields, "mpn") or "").strip() or None
    blocked = (_text(fields, "adult") or "").strip().lower() in ("yes", "true")
    summary = clean(_text(fields, "description"), MAX_SUMMARY) or None
    build = partial(
        make_candidate, source, key=code or link or title, title=title, category=category, shop=shop, link=link,
        now=now, today=today, summary=summary, blocked=blocked, featured=True,  # every feed is a deal feed
        posted_at=_item_date(fields),
    )
    if page is not None:  # the price was read where it is sold: trust 0.8, the feed's own price is unused
        return build(
            price=page.price, currency=page.currency, reference=page.list_price, delivery=page.delivery,
            available=page.available, end=page.end, code=code or page.code, trust=FOLLOWED_TRUST,
        )
    listed, listed_cur = _money(_text(fields, "price"))
    if "price" not in fields and "merchant" in fields:  # a deal feed (pepper): its listed deals are open
        listed, listed_cur = _merchant_money(fields)
        own = clean(_text(fields, "category"), 80).casefold()
        return build(
            price=listed, currency=listed_cur, reference=was_price(_text(fields, "description"), listed),
            delivery=None, available=listed > 0, end=None, code=code, trust=source.trust,
            category=category or PEPPER_CATEGORIES.get(own, own),
            shop=clean(fields["merchant"].get("name"), 40) or shop, reference_kind="was_price", hot=True,
        )
    sale, sale_cur = _money(_text(fields, "sale_price"))
    price, currency, reference = (sale, sale_cur, listed) if "sale_price" in fields else (listed, listed_cur, None)
    if reference is not None and (listed_cur != currency or listed <= 0):
        reference = None  # a list price in another currency or not positive is no reference
    window = (_text(fields, "sale_price_effective_date") or "").split("/")
    return build(
        price=price, currency=currency, reference=reference, delivery=_delivery(fields, currency),
        available=_in_stock(_text(fields, "availability")), end=_datetime(window[-1]) if len(window) == 2 else None,
        code=code, trust=source.trust,
    )


class Fetcher(Protocol):
    def fetch(self, source: TrendSource, url: str) -> FetchResult: ...
    def finish_run(self) -> None: ...
    def report(self) -> dict[str, dict[str, object]]: ...


class LiveSource:
    """The feed and page sources of the config, read in one refresh run with one fetcher (so the
    run's limits are shared). Never raises: a source or item that cannot be read gets a line in
    `report` and the run goes on."""

    name = "live"

    def __init__(self, trends: TrendSettings, fetcher_factory: Callable[[], Fetcher], currency: str) -> None:
        self._trends = trends
        self._factory = fetcher_factory
        self._currency = currency
        self.report: list[dict[str, str]] = []

    async def candidates(self, now: datetime, today: date) -> list[Candidate]:
        return await asyncio.to_thread(self._read, now, today)

    def _line(self, id: str, result: str) -> None:
        self.report.append({"id": id, "result": result})

    def _follower(self, fetcher: Fetcher, feed: TrendSource) -> Callable[[str], PageOffer | str]:
        def follow(url: str) -> PageOffer | str:
            if (urlsplit(url).hostname or "") not in feed.link_hosts:
                return "link_host_not_allowed"  # not requested at all
            result = fetcher.fetch(feed, url)
            if result.body is None:
                return result.skip or "unreadable"
            return read_page_offer(result.body.decode("utf-8", errors="replace"), self._currency) or "no_offer"

        return follow

    def _read(self, now: datetime, today: date) -> list[Candidate]:
        self.report = []
        sources = self._trends.sources
        feeds = [s for s in sources if s.kind == "feed"][:MAX_FEEDS_PER_RUN]
        pages = [s for s in sources if s.kind == "page"][:MAX_FEEDS_PER_RUN]
        if not feeds and not pages:
            return []
        fetcher = self._factory()
        found: list[Candidate] = []
        for feed in feeds:
            result = fetcher.fetch(feed, feed.url)
            if result.body is None:
                self._line(f"source:{feed.id}", result.skip or "unreadable")
                continue
            follow = self._follower(fetcher, feed) if feed.link_hosts else None
            try:
                items, dropped = candidates_from_feed(result.body, feed, now, today, follow)
            except UnsafeFeed:
                self._line(f"source:{feed.id}", "unsafe_feed")
            except ValueError:
                self._line(f"source:{feed.id}", "bad_feed")
            else:
                found.extend(items)
                self.report.extend(dropped)
        for page in pages:
            result = fetcher.fetch(page, page.url)
            if result.body is None:
                self._line(f"source:{page.id}", result.skip or "unreadable")
                continue
            offer = read_page_offer(result.body.decode("utf-8", errors="replace"), self._currency)
            if offer is None:
                self._line(f"source:{page.id}", "no_offer")
            else:
                found.append(page_candidate(offer, page, page.url, now, today))
        fetcher.finish_run()
        for source_id, stats in fetcher.report().items():
            line = ", ".join(f"{k} {v}" for k, v in stats.items() if k != "paused")
            self._line(f"source:{source_id}", f"fetched: {line}" + (", paused" if stats["paused"] else ""))
        return found
