"""Sample catalog and cards, tested through the public domain functions."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from decimal import Decimal

from shopperbuddy.cards import DealCard, ShopTotal
from shopperbuddy.catalog import Catalog, load_catalog


def test_catalog_has_ten_products_in_three_categories_and_six_shops() -> None:
    catalog = load_catalog()

    assert len(catalog.products) == 10
    assert len(catalog.categories) == 3
    assert len(catalog.shops) == 6
    per_product = Counter(o.offer.product_id for o in catalog.offers)
    assert all(2 <= per_product[p.id] <= 4 for p in catalog.products)
    assert set(per_product) == {p.id for p in catalog.products}


def test_fixed_sony_offers_and_benefits_match_design() -> None:
    catalog = load_catalog()

    sony = {o.offer.shop: o for o in catalog.offers_for("sony-wh1000xm5")}
    assert len(sony) == 4
    expected = {
        "SoundShop": ("299.00", "0.00", 2, date(2026, 11, 21)),
        "AudioHub": ("279.00", "4.99", 3, date(2026, 11, 20)),
        "TechMarkt": ("289.99", "0.00", 1, date(2026, 11, 21)),
        "CityElectro": ("309.00", "0.00", 2, date(2026, 11, 19)),
    }
    for shop, (price, shipping, days, found) in expected.items():
        o = sony[shop]
        assert (o.offer.price, o.offer.shipping) == (Decimal(price), Decimal(shipping))
        assert (o.delivery_days, o.offer.found_on) == (days, found)

    (deal,) = [d for d in catalog.deals if d.id == "audiohub-blackweek"]
    assert (deal.kind, deal.amount, deal.shop, deal.name) == (
        "coupon",
        Decimal("15.00"),
        "AudioHub",
        "BLACKWEEK",
    )
    (student,) = [b for b in catalog.shop_benefits if b.id == "soundshop-student"]
    assert (student.kind, student.amount, student.shop, student.name) == (
        "coupon",
        Decimal("40.00"),
        "SoundShop",
        "Student discount",
    )
    assert catalog.stacking_rules["audiohub-blackweek"].stacks_with == frozenset()
    assert catalog.stacking_rules["soundshop-student"].stacks_with == frozenset()
    assert catalog.shop("SoundShop").url == "https://example.com/soundshop"


def test_headphone_metrics_and_airpods_cost_over_300() -> None:
    catalog = load_catalog()
    metrics = {p.id: p.metrics for p in catalog.products if p.category == "headphones"}

    assert metrics == {
        "sony-wh1000xm5": {"noise_cancel": 5, "battery_h": 30, "comfort": 4},
        "bose-qc-ultra": {"noise_cancel": 5, "battery_h": 24, "comfort": 5},
        "sennheiser-momentum-4": {"noise_cancel": 4, "battery_h": 60, "comfort": 4},
        "airpods-max": {"noise_cancel": 4, "battery_h": 20, "comfort": 3},
    }
    cheapest = {
        pid: min(o.offer.price + o.offer.shipping for o in catalog.offers_for(pid))
        for pid in metrics
    }
    assert cheapest["airpods-max"] > Decimal("300.00")
    assert all(v < Decimal("300.00") for k, v in cheapest.items() if k != "airpods-max")


def test_find_product_by_alias_and_inside_longer_text() -> None:
    catalog = load_catalog()

    found = catalog.find_product("Best price for Sony WH-1000XM5, delivered by Friday")
    assert found is not None and found.id == "sony-wh1000xm5"
    xm5 = catalog.find_product("xm5")
    assert xm5 is not None and xm5.id == "sony-wh1000xm5"
    assert catalog.find_product("Zorblax 9000") is None


def test_find_category_by_keyword() -> None:
    catalog: Catalog = load_catalog()

    assert catalog.find_category("Headphones for flights under €300") == "headphones"
    assert catalog.find_category("a garden hose") is None


def test_deal_card_serialises_money_as_two_decimal_strings() -> None:
    from shopperbuddy.cards import ProductRef

    product = ProductRef(
        id="sony-wh1000xm5", name="Sony WH-1000XM5", category="headphones", icon="🎧", tint=1
    )
    best = ShopTotal(
        shop="AudioHub",
        url="https://example.com/audiohub",
        total_cost=Decimal("268.99"),
        arrives_on=date(2026, 11, 24),
        found_on=date(2026, 11, 20),
    )
    card = DealCard(
        product=product,
        best=best,
        breakdown=(),
        unconfirmed_stacking=False,
        chips=("Cheapest of 4 shops",),
        shops_checked=4,
        runner_up=None,
        others=(),
        currency="EUR",
        sample=True,
    )

    data = json.loads(json.dumps(card.to_json()))

    assert data["type"] == "deal"
    assert data["best"]["total_cost"] == "268.99"
    assert data["best"]["arrives_on"] == "2026-11-24"
    assert data["runner_up"] is None
    assert data["sample"] is True


def test_compare_card_serialises_items_and_budget() -> None:
    from shopperbuddy.cards import CompareCard, CompareItem, ProductRef

    product = ProductRef(
        id="sony-wh1000xm5", name="Sony WH-1000XM5", category="headphones", icon="🎧", tint=1
    )
    best = ShopTotal(
        shop="AudioHub",
        url="https://example.com/audiohub",
        total_cost=Decimal("268.99"),
        arrives_on=date(2026, 11, 24),
        found_on=date(2026, 11, 20),
    )
    deal = DealCard(
        product=product,
        best=best,
        breakdown=(),
        unconfirmed_stacking=False,
        chips=(),
        shops_checked=4,
        runner_up=None,
        others=(),
        currency="EUR",
        sample=True,
    )
    card = CompareCard(
        need="flight",
        budget=Decimal("300"),
        metrics=("noise cancelling", "battery life"),
        items=(
            CompareItem(
                product=product,
                chips=("noise cancelling 5/5",),
                total_cost=Decimal("268.99"),
                shop="AudioHub",
                best_fit=True,
                over_budget=False,
                reason="Top noise cancelling",
                deal=deal,
            ),
        ),
        currency="EUR",
        sample=True,
    )

    data = json.loads(json.dumps(card.to_json()))

    assert data["type"] == "compare"
    assert data["budget"] == "300.00"
    assert data["items"][0]["total_cost"] == "268.99"
    assert data["items"][0]["deal"]["best"]["total_cost"] == "268.99"
    assert data["items"][0]["product"]["id"] == "sony-wh1000xm5"
    assert data["sample"] is True


def test_question_card_serialises_choices() -> None:
    from shopperbuddy.cards import ProductRef, QuestionCard, QuestionChoice

    product = ProductRef(
        id="sony-wh1000xm5", name="Sony WH-1000XM5", category="headphones", icon="🎧", tint=1
    )
    card = QuestionCard(
        product=product,
        choices=(
            QuestionChoice("Student discount", ("soundshop-student",)),
            QuestionChoice("None of these", ()),
        ),
    )

    data = json.loads(json.dumps(card.to_json()))

    assert data["type"] == "question"
    assert data["text"] == "Do you have one of these discounts?"
    assert data["choices"] == [
        {"label": "Student discount", "benefit_ids": ["soundshop-student"]},
        {"label": "None of these", "benefit_ids": []},
    ]
