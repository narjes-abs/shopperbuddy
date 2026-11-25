"""Offer snapshot: feed items matched to catalog products, merged into a static file, read by the catalog."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from shopperbuddy.api import create_app
from shopperbuddy.cards import CompareCard, DealCard
from shopperbuddy.catalog import Catalog, load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.config import Settings, SnapshotBudget, TrendSource, load_settings
from shopperbuddy.deals import deal_search, discover, product_detail
from shopperbuddy.fetching import FetchResult
from shopperbuddy.profile import Profile
from shopperbuddy.trends import catalog_candidates
from shopperbuddy.snapshot_pages import parse_rate
from shopperbuddy.snapshot_pages import pepper_search as listings_from_search
from shopperbuddy.snapshot import (
    SnapshotOffer,
    main as snapshot_main,
    merge,
    offers_from_feed,
    offers_from_listings,
    search_queries,
    typical_prices,
)

FEED = (Path(__file__).parent / "fixtures" / "feeds" / "snapshot_group.xml").read_bytes()
SEARCH = (Path(__file__).parent / "fixtures" / "feeds" / "snapshot_search.html").read_bytes()  # made-up cards
SEARCH_SOURCE = TrendSource("deals-search", "pepper_search", "https://deals-example.test/search?q={query}", "DE", Decimal("0.8"), terms_ok=True)
TODAY = date(2026, 11, 23)
SOURCE = TrendSource("deals-group", "feed", "https://deals-example.test/rss/gruppe/kopfhoerer", "DE", Decimal("0.8"), terms_ok=True)
NOW = datetime(2026, 11, 23, 9, 0, tzinfo=UTC)
ANSWERED = Profile(benefits_answered=True)


class FakeFetcher:
    def __init__(self, body: bytes | None, search: bytes | None = None) -> None:
        self.body = body
        self.search = search
        self.urls: list[str] = []

    def fetch(self, source: TrendSource, url: str) -> FetchResult:
        self.urls.append(url)
        body = self.body if source.kind == "feed" else self.search
        return FetchResult(body=body) if body is not None else FetchResult(skip="robots_disallow")

    def finish_run(self) -> None:
        pass

    def report(self) -> dict[str, dict[str, object]]:
        return {}


def main(argv: list[str], settings: Settings, fetcher: FakeFetcher, now_fn: Callable[[], datetime], clock: Callable[[], float] = lambda: 0.0) -> int:
    return snapshot_main(argv, settings, fetcher, now_fn, clock, lambda seconds: None)  # no real waiting in tests


def _offers() -> tuple[list[SnapshotOffer], list[str]]:
    catalog = load_catalog()
    return offers_from_feed(FEED, SOURCE, catalog, typical_prices(catalog), TODAY)


def test_only_items_that_are_a_catalog_product_at_a_plausible_price_are_kept() -> None:
    offers, lines = _offers()
    assert [(o["product_id"], o["shop"], o["price"]) for o in offers] == [
        ("sony-wh1000xm5", "Example Shop", "259.00"),
        ("nike-pegasus-41", "Lauf&Co", "99.95"),  # a twice-escaped merchant name is decoded
    ]
    assert [line.split(":")[0] for line in lines] == [
        "keep sony-wh1000xm5 Example Shop 259.00 EUR",
        "drop not_the_product",  # ear pads
        "drop not_the_product",  # another generation, used
        "drop no_product",
        "keep nike-pegasus-41 Lauf&Co 99.95 EUR",
        "drop outside_price_band",  # twice the usual price: another product or a bundle
        "drop no_price",
        "drop conditional_price",  # a members-only price is not open to every shopper
        "drop not_the_product",  # "used" after character 80 of the title
    ]


def test_a_kept_offer_has_its_source_link_and_price_date_and_no_invented_shipping() -> None:
    sony = _offers()[0][0]
    assert sony == {
        "product_id": "sony-wh1000xm5", "shop": "Example Shop", "price": "259.00", "shipping": None,
        "delivery_days": None, "found_on": "2026-11-22", "source": "deals-group",
        "link": "https://deals-example.test/deals/sony-xm5-101", "title": "Sony WH-1000XM5 Kopfhörer schwarz",
    }


def test_merge_keeps_the_newest_price_per_product_and_shop_and_drops_old_offers() -> None:
    sony, nike = _offers()[0]
    older = {**sony, "price": "279.00", "found_on": "2026-11-20"}
    ancient = {**nike, "shop": "Old Shop", "found_on": "2026-09-01"}
    merged = merge([older, ancient], [sony, nike], date(2026, 11, 23))  # type: ignore[list-item]
    assert merged == [nike, sony]
    assert merge(merged, [sony, nike], date(2026, 11, 23)) == merged


def _settings(tmp_path: Path, snapshot: Path, *sources: TrendSource, **budget: float) -> Settings:
    settings = load_settings(Path("config") / "shopperbuddy.toml", env={})
    return replace(
        settings, app_path=tmp_path / "app.sqlite", threads_path=tmp_path / "threads.sqlite",
        snapshot_path=snapshot, snapshot_sources=sources or (SOURCE,), snapshot_budget=SnapshotBudget(**budget),  # type: ignore[arg-type]
    )


def test_a_run_writes_the_snapshot_and_a_second_run_changes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "deals_de.json"
    settings = _settings(tmp_path, path)
    assert main([], settings, FakeFetcher(FEED), lambda: NOW) == 0
    first = path.read_text("utf-8")
    data = json.loads(first)
    assert (data["country"], data["currency"], data["taken_at"]) == ("DE", "EUR", "2026-11-23T09:00:00+00:00")
    assert [s["name"] for s in data["shops"]] == ["Example Shop", "Lauf&Co"]
    assert main([], settings, FakeFetcher(FEED), lambda: datetime(2026, 11, 23, 18, 0, tzinfo=UTC)) == 0
    assert path.read_text("utf-8") == first
    assert "no change" in capsys.readouterr().out


def test_a_skipped_source_and_a_dry_run_write_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "deals_de.json"
    settings = _settings(tmp_path, path)
    assert main([], settings, FakeFetcher(None), lambda: NOW) == 0
    assert main(["--dry-run"], settings, FakeFetcher(FEED), lambda: NOW) == 0
    assert not path.exists()
    out = capsys.readouterr().out
    assert "deals-group feed: skipped (robots_disallow)" in out
    assert "dry run: would write 2 offers" in out


def test_without_a_snapshot_path_the_tool_writes_to_the_data_folder_and_says_how_to_use_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = replace(_settings(tmp_path, tmp_path / "x.json"), snapshot_path=None)
    assert main([], settings, FakeFetcher(FEED), lambda: NOW) == 0
    assert (tmp_path / "deals_de.json").exists()  # next to app.sqlite
    assert "set [paths] snapshot to it" in capsys.readouterr().out
    assert main([], replace(settings, snapshot_sources=()), FakeFetcher(FEED), lambda: NOW) == 1
    assert "[[snapshot.sources]]" in capsys.readouterr().err


@pytest.fixture
def snapshot_catalog(tmp_path: Path) -> Catalog:
    path = tmp_path / "deals_de.json"
    main([], _settings(tmp_path, path), FakeFetcher(FEED), lambda: NOW)
    return load_catalog(path)


def test_deal_search_on_a_snapshot_says_shipping_and_delivery_are_unknown(snapshot_catalog: Catalog) -> None:
    card = deal_search(snapshot_catalog, "Sony WH-1000XM5", ANSWERED, date(2026, 11, 23))
    assert isinstance(card, DealCard)
    best = card.to_json()["best"]
    assert best == {
        "shop": "Example Shop", "url": "https://deals-example.test/deals/sony-xm5-101", "total_cost": "259.00",
        "arrives_on": None, "found_on": "2026-11-22", "shipping_confirmed": False,
    }
    assert card.sample is False  # real price dates: the stale-price warning applies
    assert deal_search(snapshot_catalog, "AirPods Max", ANSWERED, date(2026, 11, 23)) is None  # no snapshot offer


def test_the_product_page_shows_unknown_shipping_as_null(snapshot_catalog: Catalog) -> None:
    detail = product_detail(snapshot_catalog, "nike-pegasus-41", ANSWERED, date(2026, 11, 23))
    assert detail is not None
    (row,) = detail.to_json()["offers"]
    assert (row["shipping"], row["arrives_on"], row["shipping_confirmed"]) == (None, None, False)


def test_health_exposes_the_catalog_version_that_changes_with_the_offers(tmp_path: Path, snapshot_catalog: Catalog) -> None:
    settings = _settings(tmp_path, tmp_path / "deals_de.json")
    with TestClient(create_app(settings, DemoChatModel(catalog=snapshot_catalog), "demo", catalog=snapshot_catalog)) as client:
        version = client.get("/health").json()["catalog_version"]
    data = json.loads((tmp_path / "deals_de.json").read_text("utf-8"))
    assert version == data["version"] != "sample"
    assert load_catalog().version == "sample"


def test_a_configured_snapshot_that_does_not_exist_stops_the_start_with_the_fix(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="run scripts/snapshot_deals.py first"):
        load_catalog(tmp_path / "missing.json")


def test_discovery_on_a_snapshot_uses_only_products_with_offers(snapshot_catalog: Catalog) -> None:
    card = discover(snapshot_catalog, "headphones", None, ANSWERED, date(2026, 11, 23))
    assert isinstance(card, CompareCard)
    assert [i.product.id for i in card.items] == ["sony-wh1000xm5"]


def test_a_snapshot_gives_no_sample_trend_cards(snapshot_catalog: Catalog) -> None:
    assert catalog_candidates(snapshot_catalog, ANSWERED, date(2026, 11, 23), NOW) == []
    assert catalog_candidates(load_catalog(), ANSWERED, date(2026, 11, 23), NOW) != []


def test_an_empty_snapshot_answers_every_deal_search_with_none(tmp_path: Path) -> None:
    path = tmp_path / "empty.json"
    path.write_text(json.dumps({"country": "DE", "currency": "EUR", "shops": [], "offers": []}))
    empty = load_catalog(path)
    assert deal_search(empty, "Sony WH-1000XM5", ANSWERED, date(2026, 11, 23)) is None
    assert discover(empty, "headphones", None, ANSWERED, date(2026, 11, 23)) is not None


def test_a_search_page_gives_only_open_offers_for_the_catalog_product_sold_in_germany() -> None:
    catalog = load_catalog()
    listings = listings_from_search(SEARCH)
    assert listings is not None
    offers, lines = offers_from_listings(listings, SEARCH_SOURCE, catalog, typical_prices(catalog), TODAY)
    assert [(o["product_id"], o["shop"], o["price"], o["shipping"]) for o in offers] == [
        ("sony-wh1000xm5", "Example Shop", "259.00", "0.00"),  # free shipping is stated
        ("bose-qc-ultra", "Klangladen", "299.00", "4.99"),
        ("nike-pegasus-41", "Lauf&Co", "99.95", None),  # shipping not stated: unknown, not free
    ]
    assert [line.split(":")[0] for line in lines[3:]] == [
        "drop expired", "drop other_model", "drop other_model", "drop bundle", "drop foreign_shop",
        "drop local_only", "drop conditional_price", "drop too_old",
    ]  # "QC Ultra 2" and "MacBook Air 13 M4" name another model; a card that is not JSON is skipped


def test_each_product_is_searched_by_its_name_and_a_longer_alias_the_name_lacks() -> None:
    catalog = load_catalog()
    bose, sony = catalog.product("bose-qc-ultra"), catalog.product("sony-wh1000xm5")
    assert bose is not None and sony is not None
    assert search_queries(bose) == ["Bose QC Ultra", "quietcomfort ultra"]
    assert search_queries(sony) == ["Sony WH-1000XM5"]


def test_a_run_searches_every_product_and_prints_a_count_per_product_and_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fetcher = FakeFetcher(FEED, SEARCH)
    settings = _settings(tmp_path, tmp_path / "deals_de.json", SEARCH_SOURCE, SOURCE)
    assert main(["--dry-run"], settings, fetcher, lambda: NOW) == 0
    searches = [u for u in fetcher.urls if "search" in u]
    assert len(searches) == 12 and searches[0] == "https://deals-example.test/search?q=Sony+WH-1000XM5"
    out = capsys.readouterr().out
    assert "deals-search bose-qc-ultra 'quietcomfort ultra': 3 kept of 11" in out
    assert "  sony-wh1000xm5: deals-search 1, deals-group 1" in out  # the same card on every page counts once


def test_a_run_stops_at_each_budget_and_names_it(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "deals_de.json"
    few = _settings(tmp_path, path, SEARCH_SOURCE, max_requests_per_source=2, max_products=3, max_pages_per_product=1)
    fetcher = FakeFetcher(FEED, SEARCH)
    main(["--dry-run"], few, fetcher, lambda: NOW)
    out = capsys.readouterr().out
    assert len(fetcher.urls) == 2
    assert "budget max_products (3) hit: 7 products not searched" in out
    assert "budget max_pages_per_product (1) hit: bose-qc-ultra skips ['quietcomfort ultra']" in out
    assert "deals-search: budget max_requests_per_source (2) hit" in out
    slow = FakeFetcher(FEED, SEARCH)
    main(["--dry-run"], _settings(tmp_path, path, SEARCH_SOURCE, run_timeout_s=180), slow, lambda: NOW, lambda: 500.0 if slow.urls else 0.0)
    assert len(slow.urls) == 1
    assert "budget run_timeout_s (180 s) hit" in capsys.readouterr().out


def test_the_budget_and_search_sources_are_checked_at_start(tmp_path: Path) -> None:
    text = (Path("config") / "shopperbuddy.toml").read_text("utf-8")
    for wrong, message in (
        ("min_interval_s = 3 ", "at least 3", ),
        ('url = "https://www.mydealz.de/search?q={query}"', "must contain {query}"),
    ):
        bad = text.replace("min_interval_s = 3 ", "min_interval_s = 1 ") if "min" in wrong else text.replace(wrong, 'url = "https://www.mydealz.de/search"')
        config = tmp_path / "bad.toml"
        config.write_text(bad, "utf-8")
        with pytest.raises(ValueError, match=message):
            load_settings(config, env={})
    budget = load_settings(Path("config") / "shopperbuddy.toml", env={}).snapshot_budget
    assert budget == SnapshotBudget(3.0, 20, 10, 2, 1048576, 300.0)


def test_stated_shipping_reaches_the_total_and_is_marked_confirmed(tmp_path: Path) -> None:
    path = tmp_path / "deals_de.json"
    main([], _settings(tmp_path, path, SEARCH_SOURCE), FakeFetcher(None, SEARCH), lambda: NOW)
    card = deal_search(load_catalog(path), "Bose QC Ultra", ANSWERED, TODAY)
    assert isinstance(card, DealCard)
    best = card.to_json()["best"]
    assert (best["shop"], best["total_cost"], best["shipping_confirmed"]) == ("Klangladen", "303.99", True)  # 299.00 + 4.99


FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
CHECK24 = TrendSource(
    "compare", "check24_compare", "https://www.check24.de/suche/?q={query}", "DE", Decimal("0.8"), terms_ok=True,
    link_hosts=("preisvergleich.check24.de",),
)
CASHBACK = TrendSource(
    "cashback-portal", "topcashback_rates", "https://cashback.example.test/kategorie/{page}/", "DE", Decimal("0.8"),
    terms_ok=True, role="cashback", pages=("elektronik",),
)
POINTS = TrendSource(
    "points-portal", "payback_rates", "https://points.example.test/shops", "DE", Decimal("0.8"), terms_ok=True, role="cashback",
)


class PageFetcher(FakeFetcher):
    """Serves a body per page kind: search, product page, or rate page."""

    def __init__(self, pages: Mapping[str, bytes | None]) -> None:
        super().__init__(None)
        self.pages = pages

    def fetch(self, source: TrendSource, url: str) -> FetchResult:
        self.urls.append(url)
        key = "product" if "/ul/" in url else source.kind
        body = self.pages.get(key)
        return FetchResult(body=body) if body is not None else FetchResult(skip="http_403")


def _compare_run(tmp_path: Path, path: Path, product_page: bytes | None, capsys: pytest.CaptureFixture[str]) -> str:
    pages = {"check24_compare": (FIXTURES / "check24_search.html").read_bytes(), "product": product_page}
    settings = _settings(tmp_path, path, CHECK24, max_products=1)
    assert main([], settings, PageFetcher(pages), lambda: NOW) == 0
    return capsys.readouterr().out


def test_a_compare_search_picks_the_catalog_product_and_keeps_every_new_shop_offer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "deals_de.json"
    out = _compare_run(tmp_path, path, (FIXTURES / "check24_product.html").read_bytes(), capsys)
    assert "picked: Sony WH-1000XM5 Over-Ear-Kopfhörer, schwarz" in out  # not the earbuds, not another host
    offers = json.loads(path.read_text("utf-8"))["offers"]
    assert [(o["shop"], o["price"], o["shipping"], o["delivery_days"], o["found_on"]) for o in offers] == [
        ("Example Shop", "249.00", "4.99", 3, "2026-11-23"),
        ("Notebooksbilliger.de", "259.00", "0.00", 5, "2026-11-23"),
    ]  # the used offer is left out
    assert {o["link"] for o in offers} == {"https://preisvergleich.check24.de/ul/kopfhoerer/BBB-sony-wh-1000xm5.html"}
    card = deal_search(load_catalog(path), "Sony WH-1000XM5", ANSWERED, TODAY)
    assert isinstance(card, DealCard)
    best = card.to_json()["best"]
    assert (best["total_cost"], best["shipping_confirmed"], best["arrives_on"]) == ("253.99", True, "2026-11-26")


def test_a_new_product_page_replaces_that_products_old_compare_rows(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "deals_de.json"
    _compare_run(tmp_path, path, (FIXTURES / "check24_product.html").read_bytes(), capsys)
    data = json.loads(path.read_text("utf-8"))
    data["offers"].append({**data["offers"][0], "shop": "Gone Shop"})
    path.write_text(json.dumps(data), "utf-8")
    _compare_run(tmp_path, path, (FIXTURES / "check24_product.html").read_bytes(), capsys)
    assert "Gone Shop" not in path.read_text("utf-8")


def test_a_page_in_another_format_is_reported_not_counted_as_empty(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _compare_run(tmp_path, tmp_path / "deals_de.json", b"<html>Bitte Cookies erlauben</html>", capsys)
    assert "compare sony-wh1000xm5 'Sony WH-1000XM5': page not recognised" in out


def test_cashback_portals_give_one_rate_per_shop_and_the_catalog_looks_it_up_exactly(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "deals_de.json"
    pages = {"topcashback_rates": (FIXTURES / "topcashback_category.html").read_bytes(),
             "payback_rates": (FIXTURES / "payback_shops.html").read_bytes()}
    assert main([], _settings(tmp_path, path, CASHBACK, POINTS), PageFetcher(pages), lambda: NOW) == 0
    out = capsys.readouterr().out
    assert "cashback cashback-portal: 3 shops" in out and "cashback points-portal: 4 shops" in out
    data = json.loads(path.read_text("utf-8"))
    assert {(s["id"], s["role"]) for s in data["sources"]} == {("cashback-portal", "cashback"), ("points-portal", "cashback")}
    catalog = load_catalog(path)
    assert [(r.portal, r.unit, r.value, r.up_to, r.text) for r in catalog.cashback_for("OTTO")] == [
        ("cashback-portal", "percent", Decimal("4"), False, "4% Cashback"),
        ("points-portal", "points_per_eur", Decimal("0.5"), False, "1 °P pro 2 €"),  # not OTTO Office's rate
    ]
    assert [r.text for r in catalog.cashback_for("Notebooksbilliger")] == ["Bis zu 2,5% Cashback"]
    assert catalog.cashback_for("Example Markt")[0].unit == "other" and catalog.cashback_for("Nobody") == []
    assert catalog.offers == () and catalog.version.startswith("snapshot-")


def test_a_changed_rate_changes_the_snapshot_version(tmp_path: Path) -> None:
    path = tmp_path / "deals_de.json"
    pages = {"payback_rates": (FIXTURES / "payback_shops.html").read_bytes()}
    main([], _settings(tmp_path, path, POINTS), PageFetcher(pages), lambda: NOW)
    first = load_catalog(path).version
    pages["payback_rates"] = pages["payback_rates"].replace(b"pro 2 ", b"pro 3 ")  # Otto: 1 point per 3 euro
    main([], _settings(tmp_path, path, POINTS), PageFetcher(pages), lambda: NOW)
    load_catalog.cache_clear()
    assert load_catalog(path).version != first


@pytest.mark.parametrize(("text", "expected"), [
    ("20% Cashback", ("percent", Decimal("20"), False)),
    ("Bis zu 4,5% Cashback", ("percent", Decimal("4.5"), True)),
    ("Bis zu 50 € Cashback", ("eur", Decimal("50"), True)),
    ("1 °P pro 2 €", ("points_per_eur", Decimal("0.5"), False)),
    ("555 °P pro Abschluss", ("points", Decimal("555"), False)),
    ("Bis zu 20.000 °P", ("points", Decimal("20000"), True)),
    ("5fach °Punkte", ("other", None, False)),
])
def test_a_stated_rate_is_kept_with_its_unit(text: str, expected: tuple[str, Decimal | None, bool]) -> None:
    assert parse_rate(text) == expected


def test_a_source_role_must_fit_its_kind(tmp_path: Path) -> None:
    text = (Path("config") / "shopperbuddy.toml").read_text("utf-8")
    config = tmp_path / "bad.toml"
    config.write_text(text.replace('kind = "payback_rates"', 'kind = "payback_rates"\nrole = "price"'), "utf-8")
    with pytest.raises(ValueError, match="role must be 'cashback'"):
        load_settings(config, env={})
    roles = {s.id: s.role for s in load_settings(Path("config") / "shopperbuddy.toml", env={}).snapshot_sources}
    assert roles["check24"] == "price" and roles["topcashback"] == roles["payback"] == "cashback"
