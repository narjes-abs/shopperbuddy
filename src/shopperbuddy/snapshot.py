"""Offer snapshot: price offers and cashback rates from German sources, kept in one static file.

A run reads each `[[snapshot.sources]]` entry through the polite fetcher (ADR 0005): a feed or rate
page once per page, a search page once per catalog product query, and for CHECK24 the product page
the search found. Price offers (role "price") are kept when their title names a catalog product;
cashback rates (role "cashback") are kept per shop. Both are merged into the file at `[paths]
snapshot` (else `data/deals_de.json`), which the catalog reads (`catalog.load_catalog`). Pages are
parsed by code (`snapshot_pages`); no page reaches a model. Numbers come only from structured
fields. A run stops cleanly at the first `[snapshot]` budget it hits and prints which one.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING, Any, TypedDict
from urllib.parse import quote_plus

from shopperbuddy.catalog import Catalog, Product, load_catalog, offers_version, shop_key
from shopperbuddy.config import QUERY_KINDS, Settings, TrendSource
from shopperbuddy.snapshot_pages import (
    Listing,
    Rate,
    check24_offers,
    check24_results,
    listings_from_feed,
    payback_rates,
    pepper_search,
    topcashback_rates,
)
from shopperbuddy.trend_offer import MAX_TITLE, clean

if TYPE_CHECKING:
    from shopperbuddy.trend_feeds import Fetcher

FORMAT = 2
DEFAULT_FILE = "deals_de.json"
KEEP_DAYS = 30
# Used, refurbished, spare-part and accessory listings, another product type, and a generation the
# product name lacks: a title naming the product is not that product's offer.
NOT_THE_PRODUCT = re.compile(
    r"\b(whd|warehouse|b-ware|gebraucht|refurbished|generalüberholt|renewed|ersatz\w*|ohrpolster|"
    r"polster|hülle|case|tasche|cover|kabel|adapter|zubehör|zustand|personalisiert|earbuds|in-ear)\b|\b\d+\.?\s*gen\b",
    re.IGNORECASE,
)
# A price only some shoppers get (Corporate Benefits, a club, "effektiv" after a voucher or cashback)
# is not an offer: Deal search applies benefits itself, from the shopper's profile.
CONDITIONAL_PRICE = re.compile(
    r"\[cb\]|corporate benefits|effektiv|\beff\.|\bmit (payback|prime|unidays)\b|shoop|cashback",
    re.IGNORECASE,
)
# More than one unit for one price.
BUNDLE = re.compile(r"\b[2-9]\s*x\b|\bdoppelpack\b|\bbundle\b|\b[2-9]\s*stück\b", re.IGNORECASE)
# One store or region only: not an offer every shopper in Germany can take.
LOCAL_ONLY = re.compile(r"\b(lokal|regional|abholung)\b", re.IGNORECASE)
# The catalog is Germany's: a shop abroad (another Amazon, a shop marked with another country) is not in it.
FOREIGN_SHOP = re.compile(r"amazon\.(?!de\b)[a-z.]+|\((?!de\))[a-z]{2}\)|österreich|schweiz|aliexpress", re.IGNORECASE)
# A price outside this share of the sample's typical price is taken for another product or a bundle.
PRICE_BAND = (Decimal("0.5"), Decimal("1.5"))


class SnapshotOffer(TypedDict):
    """One offer row of the snapshot file; the catalog reads the same keys (`catalog._offer`)."""

    product_id: str
    shop: str
    price: str
    shipping: str | None
    delivery_days: int | None
    found_on: str
    source: str
    link: str
    title: str


class SnapshotRate(TypedDict):
    """One cashback row of the snapshot file; the catalog reads the same keys (`catalog._rate`)."""

    portal: str
    shop: str
    unit: str
    value: str | None
    up_to: bool
    text: str
    found_on: str
    source: str
    link: str


def typical_prices(catalog: Catalog) -> dict[str, Decimal]:
    """The median sample price of each product: the reference for the price band."""
    prices: dict[str, list[Decimal]] = {}
    for o in catalog.offers:
        prices.setdefault(o.offer.product_id, []).append(o.offer.price)
    return {product_id: median(found) for product_id, found in prices.items()}


def other_model(title: str, product: Product) -> bool:
    """The title names a model next to the product: a number of the product name is missing
    ("MacBook Air 13 M4" for the M3) or the name is followed by another number ("QC Ultra 2")."""
    text = title.casefold()
    compact = re.sub(r"[^a-z0-9]", "", text)
    for word in re.findall(r"[\w-]+", product.name.casefold()):
        if any(c.isdigit() for c in word) and re.sub(r"[^a-z0-9]", "", word) not in compact:
            return True
    return any(
        re.search(re.escape(name.casefold()) + r"\s*(\d|ii+|iv)\b", text) for name in (product.name, *product.aliases)
    )


def product_for(title: str, catalog: Catalog) -> tuple[Product | None, str | None]:
    """The catalog product a title names, or why the title is not that product."""
    product = catalog.find_product(title)
    checks: tuple[tuple[bool, str], ...] = (
        (product is None, "no_product"),
        (bool(NOT_THE_PRODUCT.search(title)), "not_the_product"),
        (product is not None and other_model(title, product), "other_model"),
        (bool(BUNDLE.search(title)), "bundle"),
    )
    return product, next((why for failed, why in checks if failed), None)


def judge(listing: Listing, catalog: Catalog, typical: Mapping[str, Decimal], today: date) -> tuple[Product | None, str | None]:
    """The catalog product a listing is an offer for, or the reason it is not one."""
    product, named = product_for(listing.title, catalog)
    title = listing.title
    checks: tuple[tuple[bool, str], ...] = (
        (named == "no_product", "no_product"),
        (listing.expired, "expired"),
        (named is not None and named != "no_product", named or ""),
        (bool(CONDITIONAL_PRICE.search(title)), "conditional_price"),
        (listing.local or bool(LOCAL_ONLY.search(title)), "local_only"),
        (bool(FOREIGN_SHOP.search(listing.shop)), "foreign_shop"),
        (listing.price <= 0 or listing.currency != catalog.currency, "no_price"),
        (not listing.shop, "no_shop"),
        (listing.published is None, "no_date"),
        (listing.published is not None and listing.published.date() < today - timedelta(days=KEEP_DAYS), "too_old"),
    )
    reason = next((why for failed, why in checks if failed), None)
    if reason is None and product is not None and product.id in typical:
        low, high = (typical[product.id] * share for share in PRICE_BAND)
        if not low <= listing.price <= high:
            reason = "outside_price_band"
    return product, reason


def offers_from_listings(
    listings: Iterable[Listing], source: TrendSource, catalog: Catalog, typical: Mapping[str, Decimal], today: date
) -> tuple[list[SnapshotOffer], list[str]]:
    """The listings that are offers for a catalog product, and one report line per listing."""
    kept: list[SnapshotOffer] = []
    lines: list[str] = []
    for listing in listings:
        product, reason = judge(listing, catalog, typical, today)
        title = clean(listing.title, MAX_TITLE)
        if reason is not None or product is None or listing.published is None:
            lines.append(f"drop {reason}: {title}")
            continue
        shipping = None if listing.shipping is None else str(listing.shipping.quantize(Decimal("0.01")))
        kept.append(SnapshotOffer(
            product_id=product.id, shop=listing.shop, price=str(listing.price.quantize(Decimal("0.01"))),
            shipping=shipping, delivery_days=listing.delivery_days, found_on=listing.published.date().isoformat(),
            source=source.id, link=listing.link, title=title,
        ))
        lines.append(f"keep {product.id} {listing.shop} {kept[-1]['price']} {catalog.currency}: {title}")
    return kept, lines


def offers_from_feed(
    body: bytes, source: TrendSource, catalog: Catalog, typical: Mapping[str, Decimal], today: date
) -> tuple[list[SnapshotOffer], list[str]]:
    """The feed's items that are offers for a catalog product, and one report line per item."""
    return offers_from_listings(listings_from_feed(body), source, catalog, typical, today)


def search_queries(product: Product) -> list[str]:
    """What to search a product by: its name, then each longer alias the name does not contain."""
    queries = [product.name]
    for alias in sorted(product.aliases, key=len, reverse=True):
        if alias.casefold() not in " ".join(queries).casefold():
            queries.append(alias)
    return queries


def merge(
    old: Iterable[SnapshotOffer], new: Iterable[SnapshotOffer], today: date,
    replaced: Iterable[tuple[str, str]] = (),
) -> list[SnapshotOffer]:
    """One offer per product and shop, the newest price winning; offers older than KEEP_DAYS go.
    `replaced` names (source, product id) pairs whose new list is complete (a CHECK24 product page):
    their old rows go, so a shop that left the list does not linger.

    The same input always gives the same list, so a repeated run leaves the file unchanged.
    """
    oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
    gone = set(replaced)
    best: dict[tuple[str, str], SnapshotOffer] = {}
    for offer in [*(o for o in old if (o["source"], o["product_id"]) not in gone), *new]:
        key = (offer["product_id"], offer["shop"])
        if offer["found_on"] >= oldest and (key not in best or offer["found_on"] >= best[key]["found_on"]):
            best[key] = offer
    return sorted(best.values(), key=lambda o: (o["product_id"], o["shop"]))


def merge_rates(old: Iterable[SnapshotRate], new: Iterable[SnapshotRate], today: date) -> list[SnapshotRate]:
    """One rate per portal source and shop. A source read this run replaces all its old rates (its
    pages are its current list); a source not read keeps its rates until they are KEEP_DAYS old."""
    new = list(new)
    read = {r["source"] for r in new}
    oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
    best: dict[tuple[str, str], SnapshotRate] = {}
    for rate in [*(r for r in old if r["source"] not in read and r["found_on"] >= oldest), *new]:
        best.setdefault((rate["source"], shop_key(rate["shop"])), rate)
    return sorted(best.values(), key=lambda r: (r["source"], shop_key(r["shop"])))


def snapshot_file(
    offers: list[SnapshotOffer], rates: list[SnapshotRate], catalog: Catalog, sources: Sequence[TrendSource], now: datetime
) -> dict[str, Any]:
    """The snapshot in the catalog's shape (country, currency, shops, offers), its cashback rates and
    its provenance (each source with its kind and role)."""
    shops: dict[str, str] = {}
    for offer in offers:  # sorted by product: a shop's url is the deal page of its first offer
        shops.setdefault(offer["shop"], offer["link"])
    return {
        "format": FORMAT,
        "country": catalog.country,
        "currency": catalog.currency,
        "taken_at": now.isoformat(timespec="seconds"),
        "version": offers_version([dict(o) for o in offers], [dict(r) for r in rates]),
        "sources": [{"id": s.id, "url": s.url, "kind": s.kind, "role": s.role} for s in sources],
        "shops": [{"id": re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-"), "name": name, "url": url}
                  for name, url in sorted(shops.items())],
        "offers": offers,
        "cashback": rates,
    }


def _rate_row(rate: Rate, source: TrendSource, today: date) -> SnapshotRate:
    return SnapshotRate(
        portal=source.id, shop=rate.shop, unit=rate.unit, value=None if rate.value is None else str(rate.value),
        up_to=rate.up_to, text=rate.text, found_on=today.isoformat(), source=source.id, link=rate.link,
    )


class _Budget:
    """The run's fetch budget: one request at a time, spaced per source, capped per source and in time."""

    def __init__(self, settings: Settings, fetcher: Fetcher, clock: Callable[[], float], sleep: Callable[[float], None]) -> None:
        self.b = settings.snapshot_budget
        self.fetcher = fetcher
        self.clock = clock
        self.sleep = sleep
        self.started = clock()
        self.sent: dict[str, int] = {}
        self.last: dict[str, float] = {}
        self.timed_out = False

    def fetch(self, source: TrendSource, url: str, label: str) -> bytes | None:
        if self.timed_out or self.clock() - self.started > self.b.run_timeout_s:
            if not self.timed_out:
                print(f"budget run_timeout_s ({self.b.run_timeout_s:g} s) hit: the run stops here")
            self.timed_out = True
            return None
        count = self.sent.get(source.id, 0)
        if count >= self.b.max_requests_per_source:
            if count == self.b.max_requests_per_source:
                print(f"{source.id}: budget max_requests_per_source ({self.b.max_requests_per_source}) hit")
                self.sent[source.id] = count + 1
            return None
        self.sent[source.id] = count + 1
        # A source can span hosts (CHECK24 search and product pages); the fetcher spaces per host,
        # so space per source here as well.
        if (last := self.last.get(source.id)) is not None and (wait := self.b.min_interval_s - (self.clock() - last)) > 0:
            self.sleep(wait)
        before = _sent(self.fetcher, source.id)
        result = self.fetcher.fetch(source, url)
        if before is None or _sent(self.fetcher, source.id) != before:  # a cached body sent nothing
            self.last[source.id] = self.clock()
        if result.body is None:
            why = {"too_large": "budget max_body_bytes", "run_limit": "budget max_requests_per_source (run cap)"}
            print(f"{source.id} {label}: skipped ({why.get(result.skip or '', result.skip)})")
        return result.body


def _sent(fetcher: Fetcher, source_id: str) -> object:
    sent = fetcher.report().get(source_id, {}).get("sent")
    return sent


@dataclass(frozen=True)
class _Request:
    source: TrendSource
    url: str
    label: str  # "feed", a page, or the product id and query of a search
    product: Product | None = None


def _plan(settings: Settings, catalog: Catalog) -> tuple[list[_Request], list[str]]:
    """Every first request of the run in order, cut to the product and page budgets, and what was cut.
    A CHECK24 search spends one of its product's pages; the product page it finds is the other."""
    budget = settings.snapshot_budget
    products = catalog.products[: budget.max_products]
    notes = []
    if len(catalog.products) > len(products):
        notes.append(f"budget max_products ({budget.max_products}) hit: {len(catalog.products) - len(products)} products not searched")
    plan: list[_Request] = []
    for source in settings.snapshot_sources:
        if source.kind not in QUERY_KINDS:
            pages = source.pages or ("",)
            plan.extend(_Request(source, source.url.replace("{page}", page), page or source.kind) for page in pages)
            continue
        searches = budget.max_pages_per_product - (1 if source.kind == "check24_compare" else 0)
        for product in products:
            queries = search_queries(product)
            if len(queries) > searches:
                notes.append(f"{source.id}: budget max_pages_per_product ({budget.max_pages_per_product}) hit: {product.id} skips {queries[searches:]}")
            for query in queries[:searches]:
                url = source.url.replace("{query}", quote_plus(query))
                plan.append(_Request(source, url, f"{product.id} '{query}'", product))
    return plan, notes


def _price_listings(
    request: _Request, body: bytes, catalog: Catalog, typical: Mapping[str, Decimal], budget: _Budget, now: datetime
) -> tuple[list[Listing] | None, set[tuple[str, str]]]:
    """The listings one price request gives, and the (source, product) lists it replaces in full."""
    source = request.source
    if source.kind == "feed":
        return listings_from_feed(body), set()
    if source.kind == "pepper_search":
        return pepper_search(body), set()
    results = check24_results(body)
    if results is None or request.product is None:
        return None, set()
    picked = None
    band = typical.get(request.product.id)
    for title, url, lowest in results:
        product, reason = product_for(title, catalog)
        if band is not None and lowest is not None and not band * PRICE_BAND[0] <= lowest <= band * PRICE_BAND[1]:
            continue  # an accessory or another product at a price far from the product's
        if reason is None and product is not None and product.id == request.product.id:
            picked = (title, url)
            break
    if picked is None:
        print(f"  no result is {request.product.id} ({len(results)} results)")
        return [], set()
    print(f"  picked: {clean(picked[0], MAX_TITLE)}")
    page = budget.fetch(source, picked[1], f"{request.product.id} product page")
    if page is None:
        return [], set()
    listings = check24_offers(page, picked[0], picked[1], now)
    return listings, set() if listings is None else {(source.id, request.product.id)}


def main(
    argv: Sequence[str] | None = None,
    settings: Settings | None = None,
    fetcher: Fetcher | None = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    parser = argparse.ArgumentParser(prog="scripts/snapshot_deals.py", description="Take a static offer snapshot.")
    parser.add_argument("--dry-run", action="store_true", help="fetch and report, but do not write the file")
    args = parser.parse_args(argv)
    from shopperbuddy.config import load_settings
    from shopperbuddy.fetch_store import FetchStore
    from shopperbuddy.fetching import PoliteFetcher

    settings = settings or load_settings()
    if not settings.snapshot_sources:
        print("add at least one [[snapshot.sources]] to the config file", file=sys.stderr)
        return 1
    limits = settings.snapshot_budget
    # The file the API reads (`[paths] snapshot`), else the data folder: taking a snapshot does not switch the API to it.
    path = settings.snapshot_path or settings.app_path.parent / DEFAULT_FILE
    catalog = load_catalog()
    typical = typical_prices(catalog)
    if fetcher is None:
        rules = replace(
            settings.trends, min_interval_s=limits.min_interval_s, max_body_bytes=limits.max_body_bytes,
            max_fetches_per_run=(limits.max_requests_per_source + 2) * len(settings.snapshot_sources),
        )  # the run cap leaves room for robots.txt of each host
        fetcher = PoliteFetcher.live(rules, FetchStore(settings.app_path))
    now = now_fn()
    budget = _Budget(settings, fetcher, clock, sleep)
    plan, notes = _plan(settings, catalog)
    for note in notes:
        print(note)
    found: list[SnapshotOffer] = []
    rates: list[SnapshotRate] = []
    replaced: set[tuple[str, str]] = set()
    for request in plan:
        source = request.source
        body = budget.fetch(source, request.url, request.label)
        if body is None:
            continue
        if source.role == "cashback":
            parse = topcashback_rates if source.kind == "topcashback_rates" else payback_rates
            page_rates = parse(body, request.url)
            if page_rates is None:
                print(f"{source.id} {request.label}: page not recognised")
                continue
            rates.extend(_rate_row(r, source, now.date()) for r in page_rates)
            print(f"{source.id} {request.label}: {len(page_rates)} shop rates")
            continue
        try:
            listings, complete = _price_listings(request, body, catalog, typical, budget, now)
        except ValueError as error:
            print(f"{source.id} {request.label}: skipped (not a feed: {error})")
            continue
        if listings is None:
            print(f"{source.id} {request.label}: page not recognised")
            continue
        replaced |= complete
        offers, lines = offers_from_listings(listings, source, catalog, typical, now.date())
        print(f"{source.id} {request.label}: {len(offers)} kept of {len(listings)}")
        print("\n".join(f"  {line}" for line in lines))
        found.extend(offers)
    fetcher.finish_run()
    price_sources = [s for s in settings.snapshot_sources if s.role == "price"]
    print("per product and price source: different offers kept this run")
    for product in catalog.products:
        counts = [
            f"{s.id} {len({(o['shop'], o['link']) for o in found if o['product_id'] == product.id and o['source'] == s.id})}"
            for s in price_sources
        ]
        print(f"  {product.id}: {', '.join(counts)}")
    for s in settings.snapshot_sources:
        if s.role == "cashback":
            print(f"cashback {s.id}: {len({shop_key(r['shop']) for r in rates if r['source'] == s.id})} shops")
    previous = json.loads(path.read_text("utf-8")) if path.exists() else {}
    old: list[SnapshotOffer] = previous.get("offers", [])
    old_rates: list[SnapshotRate] = previous.get("cashback", [])
    offers = merge(old, found, now.date(), replaced)
    kept_rates = merge_rates(old_rates, rates, now.date())
    shops = {o["shop"] for o in offers}
    with_rate = {s for s in shops if any(shop_key(r["shop"]) == shop_key(s) for r in kept_rates)}
    print(f"offer shops with a cashback rate: {len(with_rate)} of {len(shops)}")
    if offers == old and kept_rates == old_rates:
        print(f"no change: {path} keeps {len(offers)} offers and {len(kept_rates)} rates")
        return 0
    data = snapshot_file(offers, kept_rates, catalog, settings.snapshot_sources, now)
    if args.dry_run:
        print(f"dry run: would write {len(offers)} offers and {len(kept_rates)} rates, version {data['version']}")
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", "utf-8")
    use = "restart the API to load it" if settings.snapshot_path else "set [paths] snapshot to it and restart the API to use it"
    print(f"wrote {len(offers)} offers and {len(kept_rates)} rates to {path}, version {data['version']}; {use}")
    return 0
