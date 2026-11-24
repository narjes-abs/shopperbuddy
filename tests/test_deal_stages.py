"""Staged Deal search: prices, then benefits only for the cheapest shops, then the pricing module."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from test_api import make_settings, parse_sse

from shopperbuddy import pricing
from shopperbuddy.api import create_app
from shopperbuddy.budget import TurnBudget, TurnSpend
from shopperbuddy.catalog import CatalogOffer, load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.deal_stages import catalog_sources, match_benefits, staged_search

DAY = date(2026, 11, 20)


def offer(shop: str, price: str) -> CatalogOffer:
    return CatalogOffer(pricing.Offer("p1", shop, Decimal(price), Decimal("0"), DAY), 1)


@dataclass
class FakePrices:
    found: list[CatalogOffer]
    name: str = "price-site"
    outside: bool = True
    calls: list[str] = field(default_factory=list)

    def offers(self, product_id: str) -> Sequence[CatalogOffer]:
        self.calls.append(product_id)
        return self.found


@dataclass
class FakeCashback:
    rate: str = "0.10"
    name: str = "cashback-portal"
    outside: bool = True
    open_to_all: bool = True
    asked: list[str] = field(default_factory=list)

    def benefits_at(self, shop: str) -> Sequence[pricing.Benefit]:
        self.asked.append(shop)
        return [pricing.Benefit(f"cb-{shop}", f"Cashback {shop}", "cashback", shop, rate=Decimal(self.rate))]


SHOPS = [offer("A", "100"), offer("B", "90"), offer("C", "120"), offer("D", "95"), offer("E", "200")]


def test_stages_run_in_order_and_benefits_are_asked_only_for_the_top_shops() -> None:
    log: list[str] = []
    prices, cashback = FakePrices(SHOPS), FakeCashback()
    spend = TurnSpend(TurnBudget(top_shops=3, max_fetches=20))
    result = staged_search("p1", [prices], [cashback], [], {}, spend, log.append)
    assert result is not None
    assert cashback.asked == ["B", "D", "A"]  # cheapest first; C and E are never looked up
    assert [o.offer.shop for o in result.offers] == ["B", "D", "A"]
    assert result.shops_priced == 5 and result.complete
    assert log == ["Found prices at 5 shops", "Checking benefits for B…", "Checking benefits for D…",
                   "Checking benefits for A…", "Working out the totals"]
    assert (result.options[0].offer.shop, result.options[0].total_cost) == ("B", Decimal("81.00"))


def test_the_budget_stops_between_stages_and_the_best_so_far_is_ranked() -> None:
    log: list[str] = []
    cashback = FakeCashback()
    spend = TurnSpend(TurnBudget(top_shops=3, max_fetches=2))  # one price fetch, one benefit fetch
    result = staged_search("p1", [FakePrices(SHOPS)], [cashback], [], {}, spend, log.append)
    assert result is not None and not result.complete
    assert cashback.asked == ["B"]
    assert spend.hit == "fetches"
    assert log[-1] == "Working out the totals"
    assert [o.offer.shop for o in result.options] == ["B", "D", "A"]  # priced in code, B with cashback


def test_no_budget_for_the_price_stage_means_no_result() -> None:
    spend = TurnSpend(TurnBudget(max_fetches=1))
    spend.take_fetch()
    assert staged_search("p1", [FakePrices(SHOPS)], [FakeCashback()], [], {}, spend, lambda _: None) is None


def test_each_shop_keeps_its_cheapest_offer_across_price_sources() -> None:
    first, second = FakePrices([offer("A", "100")], "one"), FakePrices([offer("A", "80"), offer("B", "90")], "two")
    result = staged_search("p1", [first, second], [], [], {}, None, lambda _: None)
    assert result is not None
    assert [(o.offer.shop, o.offer.price) for o in result.offers] == [("A", Decimal("80")), ("B", Decimal("90"))]


def test_the_sample_catalog_is_the_fallback_for_both_stages() -> None:
    catalog = load_catalog()
    prices, benefits = catalog_sources(catalog)
    result = staged_search("sony-wh1000xm5", prices, benefits, [], catalog.stacking_rules, None, lambda _: None)
    assert result is not None and result.shops_priced == 4 and len(result.offers) == 3
    assert (result.options[0].offer.shop, result.options[0].total_cost) == ("AudioHub", Decimal("268.99"))


def test_the_progress_stream_shows_the_stages_of_a_deal_turn(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path), DemoChatModel(catalog=load_catalog()), "demo")
    with TestClient(app) as client:
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        events = parse_sse(client.post("/conversations/c1/messages?progress=true",
                                       json={"text": "Best price for Sony WH-1000XM5"}).text)
    labels = [d["label"] for n, d in events if n == "status"]
    assert "Found prices at 4 shops" in labels
    assert labels.index("Found prices at 4 shops") < labels.index("Working out the totals")
    checked = {label for label in labels if label.startswith("Checking benefits for")}
    assert len(checked) == 3  # only the 3 cheapest of 4 shops


@dataclass
class FakeHeld:
    """An account benefit source: held only, anywhere."""

    name: str = "account-benefits"
    outside: bool = False
    open_to_all: bool = False
    asked: list[str] = field(default_factory=list)

    def benefits_at(self, shop: str) -> Sequence[pricing.Benefit]:
        self.asked.append(shop)
        return [pricing.Benefit("payback", "PAYBACK", "cashback", None, rate=Decimal("0.05"))]


def _total(held_names: Sequence[str]) -> Decimal:
    result = staged_search("p1", [FakePrices([offer("A", "100")], outside=False)], [FakeHeld()], [], {},
                           TurnSpend(TurnBudget()), lambda _: None, held_names=held_names)
    assert result is not None
    return result.options[0].total_cost


def test_free_text_names_match_account_benefits_and_lower_the_total() -> None:
    base = _total([])
    assert _total(["payback"]) < base
    assert _total(["PAYBACK Karte"]) == _total(["payback"])


def test_an_unmatched_name_changes_nothing() -> None:
    assert _total(["Revolut", "ab"]) == _total([])


def test_names_are_matched_only_for_the_shops_that_reach_the_benefit_stage() -> None:
    held = FakeHeld()
    spend = TurnSpend(TurnBudget(top_shops=1))
    staged_search("p1", [FakePrices(SHOPS, outside=False)], [held], [], {}, spend, lambda _: None,
                  held_names=["payback"])
    assert held.asked == ["B"]


def test_match_benefits_rule() -> None:
    benefits = [
        pricing.Benefit("amazon-prime", "Amazon Prime", "cashback", None),
        pricing.Benefit("shoebox-card", "Cashback card", "cashback", "ShoeBox"),
    ]
    assert match_benefits(["amazon prime membership"], benefits) == {"amazon-prime"}
    assert match_benefits(["ShoeBox club"], benefits) == {"shoebox-card"}
    assert match_benefits(["card", "am", ""], benefits) == set()
