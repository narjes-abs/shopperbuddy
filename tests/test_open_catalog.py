"""Open catalog: a product the catalog lacks is looked up in a price source, kept, and priced."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from shopperbuddy.budget import TurnBudget, TurnSpend
from shopperbuddy.catalog import Catalog, load_catalog
from shopperbuddy.config import TrendSource
from shopperbuddy.deals import discover, total_cost_for
from shopperbuddy.fetching import FetchResult
from shopperbuddy.open_catalog import (
    GENERAL_LOOKUP,
    Check24Lookup,
    LookupStore,
    OpenCatalog,
    names_the_query,
    without_outliers,
)
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import make_tools

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"
SOURCE = TrendSource(
    "check24", "check24_compare", "https://www.check24.de/suche/?q={query}", "DE", Decimal("0.8"),
    terms_ok=True, link_hosts=("preisvergleich.check24.de",),
)
NOW = datetime(2026, 11, 25, 9, 0, tzinfo=UTC)
ANSWERED = Profile(benefits_answered=True)
QUERY = "Sony WH-1000XM5"


class PageFetcher:
    """The search page for a search url, the product page for any other url; counts every fetch."""

    def __init__(self, search: bytes | None = None, product: bytes | None = None) -> None:
        self.search = (FIXTURES / "check24_search.html").read_bytes() if search is None else search
        self.product = (FIXTURES / "check24_product.html").read_bytes() if product is None else product
        self.urls: list[str] = []
        self.runs = 0

    def fetch(self, source: TrendSource, url: str) -> FetchResult:
        self.urls.append(url)
        return FetchResult(body=self.search if "/suche/" in url else self.product)

    def finish_run(self) -> None:
        self.runs += 1

    def report(self) -> dict[str, dict[str, object]]:
        return {}


def empty_seed() -> Catalog:
    """The sample's shops and benefits, but no products: every product must be looked up."""
    return replace(load_catalog(), products=(), offers=())


def open_catalog(tmp_path: Path, fetcher: PageFetcher | None, now: datetime = NOW, spend: TurnSpend | None = None) -> OpenCatalog:
    lookup = None if fetcher is None else Check24Lookup(SOURCE, lambda: fetcher, lambda: now, lambda: spend)
    return OpenCatalog(empty_seed(), LookupStore(tmp_path / "app.sqlite"), lookup, lambda: now, fresh_hours=24)


def test_an_unknown_product_is_looked_up_and_priced_from_the_source(tmp_path: Path) -> None:
    fetcher = PageFetcher()
    found = open_catalog(tmp_path, fetcher).find(QUERY)
    assert [p.name for p in found] == ["Sony WH-1000XM5 Over-Ear-Kopfhörer"]
    product = found[0]
    assert product.id.startswith("web-") and product.category == GENERAL_LOOKUP and product.metrics == {}
    assert fetcher.urls[1].endswith("BBB-sony-wh-1000xm5.html")  # the clip result was skipped
    catalog = open_catalog(tmp_path, None).current()
    card = total_cost_for(catalog, product, ANSWERED, NOW.date())
    assert card is not None and card.to_json()["best"]["shop"] == "Example Shop"
    assert card.to_json()["sample"] is False  # real offers: their dates count for staleness


def test_a_second_ask_reads_the_store_and_fetches_nothing(tmp_path: Path) -> None:
    fetcher = PageFetcher()
    open_catalog(tmp_path, fetcher).find(QUERY)
    sent = len(fetcher.urls)
    again = open_catalog(tmp_path, fetcher).find(QUERY.lower())  # a new app start, other spelling
    assert again and len(fetcher.urls) == sent


def test_a_lookup_that_found_nothing_is_kept_and_not_repeated(tmp_path: Path) -> None:
    fetcher = PageFetcher(search=b"<script>\"items\":[]</script>")
    assert open_catalog(tmp_path, fetcher).find("Nothing Like This 3000") == []
    assert open_catalog(tmp_path, fetcher).find("Nothing Like This 3000") == []
    assert len(fetcher.urls) == 1


def test_a_lookup_older_than_fresh_hours_is_repeated(tmp_path: Path) -> None:
    fetcher = PageFetcher()
    open_catalog(tmp_path, fetcher).find(QUERY)
    open_catalog(tmp_path, fetcher, now=NOW + timedelta(hours=25)).find("WH-1000XM5 Sony")
    assert sum("/suche/" in u for u in fetcher.urls) == 2


def test_each_fetch_is_charged_to_the_turn_budget(tmp_path: Path) -> None:
    spend = TurnSpend(TurnBudget(max_fetches=1))
    fetcher = PageFetcher()
    assert open_catalog(tmp_path, fetcher, spend=spend).find(QUERY) == []  # no fetch left for the page
    assert spend.hit == "fetches" and len(fetcher.urls) == 1
    assert LookupStore(tmp_path / "app.sqlite").get(QUERY) is None  # a failure: the next ask tries again


def test_a_catalog_product_is_never_looked_up(tmp_path: Path) -> None:
    fetcher = PageFetcher()
    lookup = Check24Lookup(SOURCE, lambda: fetcher, lambda: NOW)
    catalog = OpenCatalog(load_catalog(), LookupStore(tmp_path / "app.sqlite"), lookup, lambda: NOW)
    assert [p.id for p in catalog.find(QUERY)] == ["sony-wh1000xm5"] and fetcher.urls == []


def test_accessories_and_far_cheaper_results_are_not_the_product() -> None:
    assert not names_the_query("Clip for Sony WH-1000XM5", QUERY)
    assert not names_the_query("Ersatzpolster Sony WH-1000XM5", QUERY)
    assert names_the_query("Trekkingrad 28 Zoll, Fahrrad für Herren", "Fahrrad")
    kept = without_outliers([("a", "u1", Decimal("19")), ("b", "u2", Decimal("240")), ("c", "u3", Decimal("260"))])
    assert [t for t, _ in kept] == ["b", "c"]


def test_discovery_outside_the_categories_compares_looked_up_products_by_total_cost(tmp_path: Path) -> None:
    catalog = open_catalog(tmp_path, PageFetcher())
    found = catalog.find("Sony", limit=3)
    assert found
    card = discover(catalog.current(), "something to ride", None, ANSWERED, date(2026, 11, 25), looked_up=found)
    assert card is not None
    body = card.to_json()
    assert body["metrics"] == [] and body["sample"] is False
    assert body["items"][0]["best_fit"] and body["items"][0]["reason"] == "Lowest total cost in this list"


def test_the_tools_fall_back_to_a_lookup(tmp_path: Path) -> None:
    profiles = ProfileStore(tmp_path / "app.sqlite")
    profiles.save(ANSWERED)
    catalog = open_catalog(tmp_path, PageFetcher())
    tools = {t.name: t for t in make_tools(empty_seed(), profiles, lambda: NOW.date(), open_catalog=catalog)}
    product = json.loads(tools["get_product"].invoke({"query": QUERY}))
    assert product["type"] == "product" and product["product"]["id"].startswith("web-")
    deal = json.loads(tools["compute_total_cost"].invoke({"product_id": product["product"]["id"]}))
    assert deal["type"] == "deal" and deal["warning"] is None  # fetched today: not stale
    listed = json.loads(tools["search_products"].invoke({"need": "a bicycle", "search": "Sony"}))
    assert listed["type"] == "compare" and listed["items"]


def test_without_a_lookup_an_unknown_product_is_still_not_found(tmp_path: Path) -> None:
    profiles = ProfileStore(tmp_path / "app.sqlite")
    tools = {t.name: t for t in make_tools(load_catalog(), profiles, lambda: NOW.date(), open_catalog=open_catalog(tmp_path, None))}
    assert json.loads(tools["get_product"].invoke({"query": "Pixel 9"}))["type"] == "none"


def test_an_unreadable_search_page_is_tried_once_more_and_never_kept(tmp_path: Path) -> None:
    fetcher = PageFetcher(search=b"<html>results drawn in the browser</html>")
    assert open_catalog(tmp_path, fetcher).find("Fahrrad") == []
    assert [u.rsplit("=", 1)[1] for u in fetcher.urls] == ["Fahrrad", "Fahrrad"]
    assert LookupStore(tmp_path / "app.sqlite").get("Fahrrad") is None  # the next ask tries again


def test_model_numbers_keep_two_lookups_apart_and_names_stop_at_the_first_comma() -> None:
    assert LookupStore.key("Fischer Montis 2.2") != LookupStore.key("Fischer Montis 3.0")
    from shopperbuddy.open_catalog import _short_name

    assert _short_name("Fischer E-Bike MTB Montis 2.2 Active, Elektrofahrrad für Damen") == "Fischer E-Bike MTB Montis 2.2 Active"


def test_the_shipped_config_turns_the_lookup_on_and_a_bad_value_names_the_setting(tmp_path: Path) -> None:
    import pytest

    from shopperbuddy.config import load_settings

    shipped = load_settings(Path("config/shopperbuddy.toml"), env={})
    assert shipped.open_catalog and shipped.lookup_fresh_hours == 24
    assert any(s.kind == "check24_compare" for s in shipped.snapshot_sources)
    text = Path("config/shopperbuddy.toml").read_text().replace("enabled = true\nfresh_hours = 24", "enabled = true\nfresh_hours = -1")
    (tmp_path / "bad.toml").write_text(text)
    with pytest.raises(ValueError, match=r"\[open_catalog\] fresh_hours"):
        load_settings(tmp_path / "bad.toml", env={})


def test_a_short_lookup_never_names_another_product_later(tmp_path: Path) -> None:
    catalog = open_catalog(tmp_path, PageFetcher())
    first = catalog.find("Sony")
    assert first and first[0].aliases == ()
    assert catalog.current().find_product("Best price for Sony WF-1000XM5") is None


def test_lookups_reuse_no_page_body_so_a_bad_page_is_fetched_fresh(tmp_path: Path) -> None:
    from shopperbuddy.config import load_settings
    from shopperbuddy.open_catalog import make_open_catalog

    shipped = load_settings(Path("config/shopperbuddy.toml"), env={})
    settings = replace(shipped, app_path=tmp_path / "app.sqlite", open_catalog=True)
    made = make_open_catalog(settings, empty_seed())
    lookup = made._lookup
    assert isinstance(lookup, Check24Lookup)
    fetcher = lookup._new_fetcher()
    assert fetcher._s.body_ttl_hours == 0  # type: ignore[attr-defined]
