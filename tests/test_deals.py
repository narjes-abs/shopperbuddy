"""Deal search, discovery and budget parsing, against the sample catalog."""

from __future__ import annotations

from datetime import date
from typing import Any
from decimal import Decimal

import pytest

from shopperbuddy.cards import CompareCard, DealCard, QuestionCard
from shopperbuddy.catalog import Catalog, load_catalog
from shopperbuddy.deals import UnknownMetric, _build_deal, deal_search, discover, parse_budget
from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.profile import Profile

TODAY = date(2026, 11, 21)
ANSWERED = Profile(benefits_answered=True)


@pytest.fixture(scope="module")
def catalog() -> Catalog:
    return load_catalog()


def test_deal_search_best_price_without_benefits(catalog: Catalog) -> None:
    card = deal_search(catalog, "Best price for Sony WH-1000XM5", ANSWERED, TODAY)
    assert isinstance(card, DealCard)
    assert card.best.shop == "AudioHub"
    assert card.best.total_cost == Decimal("268.99")
    assert card.runner_up is not None
    assert (card.runner_up.shop, card.runner_up.total_cost) == ("TechMarkt", Decimal("289.99"))
    assert card.shops_checked == 4
    assert card.chips == ("Cheapest of 4 shops checked", "BLACKWEEK −15.00")
    assert card.best.arrives_on == date(2026, 11, 24)
    assert card.currency == "EUR"
    assert card.product.id == "sony-wh1000xm5"
    assert len(card.others) == 2  # 4 shops priced; only the 3 cheapest go on (budget top_shops)


def test_deal_search_with_held_student_discount(catalog: Catalog) -> None:
    profile = Profile(benefits_answered=True, held_benefit_ids=("soundshop-student",))
    card = deal_search(catalog, "Best price for Sony WH-1000XM5", profile, TODAY)
    assert isinstance(card, DealCard)
    assert (card.best.shop, card.best.total_cost) == ("SoundShop", Decimal("259.00"))
    assert "Student discount −40.00" in card.chips


def test_deal_search_asks_when_benefits_unanswered(catalog: Catalog) -> None:
    card = deal_search(catalog, "Best price for Sony WH-1000XM5", Profile(), TODAY)
    assert isinstance(card, QuestionCard)
    assert [(c.label, c.benefit_ids) for c in card.choices] == [
        ("I have a student discount", ("soundshop-student",)),
        ("No discounts", ()),
    ]


def test_deal_search_assumes_at_level_four(catalog: Catalog) -> None:
    card = deal_search(
        catalog, "Best price for Sony WH-1000XM5", Profile(assumption_level=4), TODAY
    )
    assert isinstance(card, DealCard)


def test_deal_search_no_question_when_no_benefit_applies(catalog: Catalog) -> None:
    # No shop benefit exists at the shops that sell this product.
    card = deal_search(catalog, "Dell XPS 13", Profile(), TODAY)
    assert isinstance(card, DealCard)


def test_deal_search_unknown_product(catalog: Catalog) -> None:
    assert deal_search(catalog, "Best price for a Zorblax 9000", ANSWERED, TODAY) is None


def test_chips_come_from_step_kind_and_benefit_not_label_text() -> None:
    from shopperbuddy.deals import benefit_chips
    from shopperbuddy.pricing import BreakdownStep, StepKind

    steps = (
        BreakdownStep("Renamed price line", Decimal("100.00"), StepKind.PRICE),
        BreakdownStep("Totally different words", Decimal("-5.00"), StepKind.CASHBACK, "Card"),
        BreakdownStep("Delivery fee", Decimal("4.99"), StepKind.SHIPPING),
        BreakdownStep("Another label", Decimal("-0.20"), StepKind.POINTS, "Club (20 points)"),
    )
    assert benefit_chips(steps) == ["Card \u22125.00", "Club (20 points) \u22120.20"]


def _flights(catalog: Catalog) -> CompareCard:
    card = discover(
        catalog, "Headphones for flights under \u20ac300", Decimal("300"), ANSWERED, TODAY
    )
    assert card is not None
    return card


def test_discover_headphones_for_flights(catalog: Catalog) -> None:
    card = _flights(catalog)
    assert len(card.items) == 4
    assert card.metrics == ("noise cancelling", "battery life")
    assert card.budget == Decimal("300")
    first = card.items[0]
    assert first.product.name == "Sennheiser Momentum 4"
    assert first.best_fit
    assert first.reason == "Best battery life in this list"
    assert sum(i.best_fit for i in card.items) == 1


def test_discover_marks_over_budget(catalog: Catalog) -> None:
    airpods = next(i for i in _flights(catalog).items if i.product.id == "airpods-max")
    assert airpods.over_budget
    assert not airpods.best_fit
    assert airpods.chips[-1] == "Over budget"
    assert airpods.reason == "Over your budget"
    assert len(airpods.chips) <= 3
    assert airpods.total_cost == airpods.deal.best.total_cost > Decimal("300")


def test_discover_chips_and_order(catalog: Catalog) -> None:
    items = _flights(catalog).items
    assert items[0].chips == ("Good noise cancelling", "60 h battery")
    assert [i.product.id for i in items[1:3]] == ["sony-wh1000xm5", "bose-qc-ultra"]
    assert items[-1].product.id == "airpods-max"
    sony = items[1]
    assert sony.chips == ("Top noise cancelling", "30 h battery")
    assert sony.reason == "Best noise cancelling in this list"  # ties count


def test_discover_without_matching_word_uses_default_metrics(catalog: Catalog) -> None:
    defaults = {"headphones": ("noise_cancel", "comfort", "battery_h")}
    card = discover(catalog, "headphones", None, ANSWERED, TODAY, default_metrics=defaults)
    assert card is not None
    assert card.metrics == ("noise cancelling", "comfort", "battery life")
    assert card.budget is None
    assert not any(i.over_budget for i in card.items)


def test_discover_unknown_category(catalog: Catalog) -> None:
    assert discover(catalog, "a garden hose", None, ANSWERED, TODAY) is None


def test_discover_all_over_budget_has_no_best_fit(catalog: Catalog) -> None:
    card = discover(catalog, "laptops", Decimal("10"), ANSWERED, TODAY)
    assert card is not None
    assert not any(i.best_fit for i in card.items)
    assert all(i.over_budget for i in card.items)
    assert [i.total_cost for i in card.items] == sorted(i.total_cost for i in card.items)


@pytest.mark.parametrize(
    "text",
    ["under \u20ac300", "under 300", "below 300 euro", "<300", "Under 300,00"],
)
def test_parse_budget(text: str) -> None:
    assert parse_budget(text) == Decimal("300")


def test_parse_budget_none() -> None:
    assert parse_budget("no budget") is None
    assert parse_budget("headphones for flights") is None


def test_deal_card_has_saving_and_big_saving(catalog: Catalog) -> None:
    card = deal_search(catalog, "Best price for Sony WH-1000XM5", ANSWERED, TODAY)
    assert isinstance(card, DealCard)
    assert card.runner_up is not None
    data = card.to_json()
    assert data["saving"] == f"{card.runner_up.total_cost - card.best.total_cost:.2f}"
    assert data["saving"] == "21.00"
    assert data["big_saving"] is False


def test_deal_card_big_saving_follows_thresholds(catalog: Catalog) -> None:
    low = SavingThresholds(share=Decimal("0.05"), amount=Decimal("1000"))
    card = deal_search(catalog, "Best price for Sony WH-1000XM5", ANSWERED, TODAY, thresholds=low)
    assert isinstance(card, DealCard)
    assert card.to_json()["saving"] == "21.00"
    assert card.to_json()["big_saving"] is True  # 21.00 / 289.99 is about 7.2 %


def test_deal_card_without_runner_up_has_zero_saving(catalog: Catalog) -> None:
    product = catalog.find_product("Sony WH-1000XM5")
    assert product is not None
    one = catalog.offers_for(product.id)[:1]
    card = _build_deal(catalog, product, one, ANSWERED, TODAY)
    assert card.runner_up is None
    data = card.to_json()
    assert data["saving"] == "0.00"
    assert data["big_saving"] is False


def test_product_detail_leaves_out_a_shop_benefit_of_a_shop_that_does_not_sell_it(
    catalog: Catalog,
) -> None:
    from dataclasses import replace

    from shopperbuddy.deals import product_detail
    from shopperbuddy.pricing import Benefit

    elsewhere = Benefit("far-coupon", "Far coupon", "coupon", "NoSuchShop", amount=Decimal("5"))
    anywhere = Benefit("card-points", "Card points", "points", None, rate=Decimal("1"),
                       point_value=Decimal("0.01"))
    small = replace(catalog, deals=(), shop_benefits=(elsewhere, anywhere))
    detail = product_detail(small, "sony-wh1000xm5", ANSWERED, TODAY)
    assert detail is not None
    assert [b.id for b in detail.benefits] == ["card-points"]
    assert product_detail(small, "no-such-product", ANSWERED, TODAY) is None


# --- Runner-up only inside the configured margin (MVP 05) ---
# Sony with no benefits: best AudioHub 283.99 - 15.00 = 268.99, next TechMarkt 289.99; gap 21.00.


def _sony_card(margin: str) -> Any:
    thresholds = SavingThresholds(runner_up_margin=Decimal(margin))
    return deal_search(
        load_catalog(), "Sony WH-1000XM5", Profile(benefits_answered=True), date(2026, 11, 21), thresholds
    )


@pytest.mark.parametrize(
    ("margin", "shown"), [("21.00", True), ("21.01", True), ("20.99", False), ("0", False)]
)
def test_runner_up_is_shown_only_when_the_gap_is_within_the_margin(margin: str, shown: bool) -> None:
    card = _sony_card(margin)
    assert (card.runner_up is not None) is shown
    assert card.best.shop == "AudioHub"


def test_runner_up_gap_under_one_euro_shows_a_saving_of_zero_on_the_card(catalog: Catalog) -> None:
    # Bose QC Ultra: best AudioHub 289.00 + 4.99 - 15.00 = 278.99, next SoundShop 279.00: gap 0.01.
    card = deal_search(catalog, "Bose QC Ultra", ANSWERED, TODAY)
    assert isinstance(card, DealCard)
    assert card.to_json()["saving"] == "0.00"


def test_metrics_wanted_replace_the_metrics_chosen_from_the_need(catalog: Catalog) -> None:
    card = discover(
        catalog, "Headphones for flights", None, ANSWERED, TODAY, metrics_wanted=["Comfort", "battery_h"]
    )
    assert card is not None
    assert card.metrics == ("comfort", "battery life")


@pytest.mark.parametrize("names", [[], ["colour"], ["comfort", ""]])
def test_unknown_or_no_metric_raises_with_the_available_ones(
    catalog: Catalog, names: list[str]
) -> None:
    with pytest.raises(UnknownMetric) as raised:
        discover(catalog, "headphones", None, ANSWERED, TODAY, metrics_wanted=names)
    assert raised.value.available == ("noise cancelling", "battery life", "comfort")


def test_configured_default_metrics_are_used_when_the_need_names_none(catalog: Catalog) -> None:
    card = discover(
        catalog, "headphones", None, ANSWERED, TODAY, default_metrics={"headphones": ("comfort",)}
    )
    assert card is not None and card.metrics == ("comfort",)


def test_without_configured_defaults_every_metric_of_the_category_counts(catalog: Catalog) -> None:
    card = discover(catalog, "headphones", None, ANSWERED, TODAY)
    assert card is not None
    assert card.metrics == ("noise cancelling", "battery life", "comfort")


def test_sample_flag_follows_the_catalog(catalog: Catalog) -> None:
    from dataclasses import replace

    from shopperbuddy.deals import product_detail

    real = replace(catalog, sample=False)
    assert catalog.sample is True
    for cat, expected in ((catalog, True), (real, False)):
        deal = deal_search(cat, "Sony WH-1000XM5", ANSWERED, TODAY)
        assert isinstance(deal, DealCard)
        assert deal.to_json()["sample"] is expected
        compare = discover(cat, "Headphones for flights", Decimal("300"), ANSWERED, TODAY)
        assert compare is not None and compare.to_json()["sample"] is expected
        detail = product_detail(cat, "sony-wh1000xm5", ANSWERED, TODAY)
        assert detail is not None and detail.to_json()["deal"]["sample"] is expected


def test_the_card_says_how_many_shops_were_checked_not_how_many_it_lists(catalog: Catalog) -> None:
    card = deal_search(catalog, "Best price for Sony WH-1000XM5", ANSWERED, TODAY)
    assert isinstance(card, DealCard)
    assert 1 + len(card.others) < card.shops_checked  # the staged search keeps only the cheapest shops
    assert card.chips[0] == f"Cheapest of {card.shops_checked} shops checked"
