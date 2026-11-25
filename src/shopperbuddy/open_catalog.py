"""Open catalog: the catalog is a cache. A product it lacks is looked up in the price sources.

`OpenCatalog.current()` is the seed catalog (the packaged sample or a snapshot) plus every product
found by a lookup so far. A lookup reads a CHECK24 search page and then the product page it picks
(`snapshot_pages` parses both; no page reaches a model). The product's name and every price come
from those pages, never from a model. Found products and their offers are kept in app.sqlite, so
asking again reads the store: a lookup is repeated only after `fresh_hours`. A lookup that found
nothing is kept too, so it is not fetched again on every turn.

A looked-up product has the category `general_lookup` and no metrics: Discovery compares such
products by Total cost only. Each fetch is charged to the Turn budget (`take_fetch`).
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import quote_plus

from shopperbuddy import pricing
from shopperbuddy.budget import TurnSpend
from shopperbuddy.catalog import Catalog, CatalogOffer, Product, Shop, shop_key
from shopperbuddy.config import Settings, TrendSource
from shopperbuddy.snapshot_pages import Listing, check24_offers, check24_results

if TYPE_CHECKING:
    from shopperbuddy.trend_feeds import Fetcher

GENERAL_LOOKUP = "general_lookup"
GENERAL_SPEC: dict[str, object] = {"keywords": [], "metrics": {}, "need_metrics": {}}
LOOKUP_ICON = "🛍️"
MAX_NAME = 60
MIN_NAME = 12
SEARCH_TRIES = 2
MAX_RESULTS = 3  # products one Discovery lookup compares (each costs one product page)
# Used, spare-part and accessory listings: a search result with these words is not the product.
NOT_THE_PRODUCT = re.compile(
    r"\b(gebraucht|refurbished|generalüberholt|b-ware|ersatz\w*|zubehör|hülle|tasche|cover|kabel|"
    r"adapter|werkzeug\w*|halter\w*|schloss|ständer|pumpe|reparatur\w*)\b",
    re.IGNORECASE,
)

ACCESSORY_FOR = re.compile(r"\b(for|für|passend)\b")
OUTLIER_SHARE = Decimal("0.4")  # of the middle price among the matching results


@dataclass(frozen=True)
class Found:
    """One looked-up product and its offers, as the source gave them."""

    id: str
    name: str
    query: str
    link: str
    offers: tuple[CatalogOffer, ...]


class ProductLookup(Protocol):
    def find(self, query: str, limit: int) -> list[Found] | None:
        """Up to `limit` products a shopper's words name, with their offers; [] when none, None
        when the source could not be read (a failure: not kept, so the next ask tries again)."""
        ...


def _words(text: str) -> list[str]:
    """The words that name a product: model numbers count, even one digit ("Montis 2.2")."""
    return [w for w in re.findall(r"[0-9a-zäöüß]+", text.casefold()) if len(w) > 1 or w.isdigit()]


def _short_name(title: str) -> str:
    """The source title up to its first comma or bracket, else cut at a word boundary: the name a
    card shows ("Fischer E-Bike MTB Montis 2.2 Active, Elektrofahrrad …" -> "… Montis 2.2 Active")."""
    head = re.split(r"\s*[,(]", title, maxsplit=1)[0]
    if MIN_NAME <= len(head) <= MAX_NAME:
        return head
    if len(title) <= MAX_NAME:
        return title
    cut = title[:MAX_NAME].rsplit(" ", 1)[0]
    return cut.rstrip(" ,-–(")


def names_the_query(title: str, query: str) -> bool:
    """Every word of the query is in the title, and the title is no accessory or used item: no
    accessory word, and no "for"/"für" before the query's first word ("Clip for <product>")."""
    compact = re.sub(r"[^0-9a-zäöüß]", "", title.casefold())
    words = _words(query)
    if not words or not all(w in compact for w in words) or NOT_THE_PRODUCT.search(title):
        return False
    first = title.casefold().find(words[0])
    return not (first > 0 and ACCESSORY_FOR.search(title.casefold()[:first]))


def without_outliers(results: Sequence[tuple[str, str, Decimal | None]]) -> list[tuple[str, str]]:
    """Drop a result priced far below the others (an accessory that names the product)."""
    prices = sorted(p for _, _, p in results if p is not None)
    floor = prices[len(prices) // 2] * OUTLIER_SHARE if len(prices) > 1 else Decimal(0)
    return [(t, u) for t, u, p in results if p is None or p >= floor]


def product_id(link: str) -> str:
    return "web-" + hashlib.sha256(link.encode()).hexdigest()[:12]


def _offer(listing: Listing, pid: str, source_id: str) -> CatalogOffer:
    shipping = listing.shipping
    return CatalogOffer(
        offer=pricing.Offer(
            product_id=pid, shop=listing.shop, price=listing.price.quantize(Decimal("0.01")),
            shipping=Decimal("0.00") if shipping is None else shipping.quantize(Decimal("0.01")),
            found_on=(listing.published or datetime.now(UTC)).date(),
        ),
        delivery_days=listing.delivery_days, source=source_id, link=listing.link,
        shipping_known=shipping is not None,
    )


class Check24Lookup:
    """Look products up on a `check24_compare` source: the search page, then each picked product page.
    Each lookup is one fetch run with its own fetcher (`new_fetcher`), so run limits start fresh."""

    def __init__(
        self, source: TrendSource, new_fetcher: Callable[[], Fetcher],
        now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
        spend_fn: Callable[[], TurnSpend | None] = lambda: None,
    ) -> None:
        self._source = source
        self._new_fetcher = new_fetcher
        self._now = now_fn
        self._spend = spend_fn

    def _get(self, fetcher: Fetcher, url: str) -> bytes | None:
        spend = self._spend()
        if spend is not None and not spend.take_fetch():
            return None
        result = fetcher.fetch(self._source, url)
        return result.body if result.skip is None else None

    def find(self, query: str, limit: int) -> list[Found] | None:
        fetcher = self._new_fetcher()
        try:
            return self._find(fetcher, query, limit)
        finally:
            fetcher.finish_run()

    def _search(self, fetcher: Fetcher, query: str) -> list[tuple[str, str, Decimal | None]] | None:
        """The search page's results. CHECK24 sometimes answers with a page that draws its results
        in the browser (nothing to read): then it is fetched once more (lookups keep no page body,
        see `make_open_catalog`, so the second try is a new request)."""
        url = self._source.url.replace("{query}", quote_plus(query))
        results = None
        for _ in range(SEARCH_TRIES):
            body = self._get(fetcher, url)
            results = check24_results(body) if body else None
            if results is not None:
                break
        return results

    def _find(self, fetcher: Fetcher, query: str, limit: int) -> list[Found] | None:
        results = self._search(fetcher, query)
        if results is None:
            return None
        named = [r for r in results if names_the_query(r[0], query)]
        picked = without_outliers(named)[:limit]
        found: list[Found] = []
        unread = 0
        for title, link in picked:
            page = self._get(fetcher, link)
            listings = check24_offers(page, title, link, self._now()) if page else None
            unread += listings is None
            pid = product_id(link)
            offers = tuple(
                _offer(item, pid, self._source.id) for item in listings or []
                if item.shop and item.price > 0 and item.currency == "EUR"
            )
            if offers:
                found.append(Found(pid, _short_name(title), query, link, offers))
        if picked and not found and unread:
            return None  # no product page could be read: a failure, not "nothing found"
        return found


def _offer_row(o: CatalogOffer) -> dict[str, Any]:
    return {
        "shop": o.offer.shop, "price": str(o.offer.price), "shipping": str(o.offer.shipping),
        "found_on": o.offer.found_on.isoformat(), "delivery_days": o.delivery_days, "source": o.source,
        "link": o.link, "shipping_known": o.shipping_known,
    }


def _offer_from_row(pid: str, row: dict[str, Any]) -> CatalogOffer:
    return CatalogOffer(
        offer=pricing.Offer(
            product_id=pid, shop=row["shop"], price=Decimal(row["price"]), shipping=Decimal(row["shipping"]),
            found_on=datetime.fromisoformat(row["found_on"]).date(),
        ),
        delivery_days=row["delivery_days"], source=row["source"], link=row["link"],
        shipping_known=bool(row["shipping_known"]),
    )


class LookupStore:
    """Looked-up products in app.sqlite, one row per query: the products found (maybe none) and when."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS looked_up_products ("
                "query_key TEXT PRIMARY KEY, found_at TEXT NOT NULL, products TEXT NOT NULL)"
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    @staticmethod
    def key(query: str) -> str:
        return " ".join(_words(query))

    def save(self, query: str, found: Sequence[Found], at: datetime) -> None:
        rows = [{"id": f.id, "name": f.name, "query": f.query, "link": f.link,
                 "offers": [_offer_row(o) for o in f.offers]} for f in found]
        with self._connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO looked_up_products VALUES (?, ?, ?)",
                (self.key(query), at.isoformat(), json.dumps(rows)),
            )

    def get(self, query: str) -> tuple[datetime, list[Found]] | None:
        with self._connect() as db:
            row = db.execute(
                "SELECT found_at, products FROM looked_up_products WHERE query_key = ?", (self.key(query),)
            ).fetchone()
        return None if row is None else (datetime.fromisoformat(row[0]), self._found(row[1]))

    def every(self) -> list[Found]:
        """Every product ever found, the newest lookup winning when two queries found one product."""
        with self._connect() as db:
            rows = db.execute("SELECT products FROM looked_up_products ORDER BY found_at").fetchall()
        by_id = {f.id: f for (products,) in rows for f in self._found(products)}
        return list(by_id.values())

    @staticmethod
    def _found(text: str) -> list[Found]:
        return [
            Found(r["id"], r["name"], r["query"], r["link"], tuple(_offer_from_row(r["id"], o) for o in r["offers"]))
            for r in json.loads(text)
        ]


class OpenCatalog:
    """The seed catalog plus every looked-up product. `lookup` None: the seed only (tests, no network)."""

    def __init__(
        self, seed: Catalog, store: LookupStore, lookup: ProductLookup | None = None,
        now_fn: Callable[[], datetime] = lambda: datetime.now(UTC), fresh_hours: int = 24,
    ) -> None:
        self.seed = seed
        self._store = store
        self._lookup = lookup
        self._now = now_fn
        self._fresh = timedelta(hours=fresh_hours)
        self._lock = threading.Lock()
        self._current: Catalog | None = None

    def current(self) -> Catalog:
        with self._lock:
            if self._current is None:
                self._current = with_found(self.seed, self._store.every())
            return self._current

    def find(self, query: str, limit: int = 1) -> list[Product]:
        """The products the shopper's words name: the catalog's own match first, else a lookup."""
        catalog = self.current()
        known = catalog.find_product(query)
        if known is not None:
            return [known]
        kept = self._store.get(query)
        if kept is not None and (self._lookup is None or self._now() - kept[0] < self._fresh):
            found = kept[1]
        elif self._lookup is None:
            return []
        else:
            # A Discovery search's products keep no alias: "Fahrrad" must not name one bike later.
            looked = self._lookup.find(query, limit)
            if looked is None:  # the source failed: keep nothing, so the next ask tries again
                return []
            found = looked
            self._store.save(query, found, self._now())
            with self._lock:
                self._current = None
            catalog = self.current()
        return [p for f in found[:limit] if (p := catalog.product(f.id)) is not None]


def with_found(seed: Catalog, found: Sequence[Found]) -> Catalog:
    """The seed catalog with the found products, their offers and shops added."""
    if not found:
        return seed
    ids = {f.id for f in found}
    products = tuple(
        # No alias: the shopper's words ("Sony") would name this product in later, other requests.
        # Asking again with the same words finds it through the store (`OpenCatalog.find`).
        Product(f.id, f.name, (), GENERAL_LOOKUP, LOOKUP_ICON, 0, {}) for f in found
    )
    offers = tuple(o for f in found for o in f.offers)
    known = {shop_key(s.name) for s in seed.shops}
    shops: dict[str, Shop] = {}
    for f in found:
        for o in f.offers:
            if shop_key(o.offer.shop) not in known:
                shops.setdefault(o.offer.shop, Shop(shop_key(o.offer.shop), o.offer.shop, o.link or f.link))
    return replace(
        seed,
        categories={**seed.categories, GENERAL_LOOKUP: GENERAL_SPEC},
        products=tuple(p for p in seed.products if p.id not in ids) + products,
        shops=seed.shops + tuple(shops.values()),
        offers=tuple(o for o in seed.offers if o.offer.product_id not in ids) + offers,
    )


def make_open_catalog(
    settings: Settings, seed: Catalog, now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> OpenCatalog:
    """The app's open catalog: the store always (earlier finds stay readable), a live lookup only
    when `[open_catalog] enabled` and a `check24_compare` snapshot source is configured."""
    store = LookupStore(settings.app_path)
    source = next((s for s in settings.snapshot_sources if s.kind == "check24_compare"), None)
    lookup: ProductLookup | None = None
    if settings.open_catalog and source is not None:
        from shopperbuddy.deal_stages import _turn_spend
        from shopperbuddy.fetch_store import FetchStore
        from shopperbuddy.fetching import PoliteFetcher

        rules = replace(  # the snapshot's polite pace and body cap; no page body is reused, since
            # the lookup store keeps the result (and a bad page must not come back from a cache)
            settings.trends, min_interval_s=settings.snapshot_budget.min_interval_s,
            max_body_bytes=settings.snapshot_budget.max_body_bytes, body_ttl_hours=0,
        )
        store_path = settings.app_path
        lookup = Check24Lookup(source, lambda: PoliteFetcher.live(rules, FetchStore(store_path)), now_fn, _turn_spend)
    return OpenCatalog(seed, store, lookup, now_fn, settings.lookup_fresh_hours)
