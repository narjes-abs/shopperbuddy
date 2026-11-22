"""Deal search and discovery: pure functions over the sample catalog, no LLM.

Prices and totals come from `pricing.rank_ways_to_buy` (ADR 0002); this module
only picks offers, shapes cards and scores products.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import cast

from shopperbuddy import pricing
from shopperbuddy.cards import (
    CompareCard,
    CompareItem,
    DealCard,
    ProductRef,
    QuestionCard,
    QuestionChoice,
    ShopTotal,
)
from shopperbuddy.catalog import Catalog, CatalogOffer, Product
from shopperbuddy.profile import Profile

MINUS = "−"
_BENEFIT_KINDS = (pricing.StepKind.COUPON, pricing.StepKind.CASHBACK, pricing.StepKind.POINTS)
_ASK_AT_OR_BELOW = 3
_MAX_METRIC_CHIPS = 2
_BUDGET = re.compile(r"(?:under|below|<)\s*[€$]?\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE)


def product_ref(product: Product) -> ProductRef:
    return ProductRef(product.id, product.name, product.category, product.icon, product.tint)


def benefit_chips(breakdown: Sequence[pricing.BreakdownStep]) -> list[str]:
    """One chip per benefit step (coupon, cashback, points), by step kind, never by label text."""
    return [
        f"{step.benefit} {MINUS}{abs(step.amount):.2f}"
        for step in breakdown
        if step.kind in _BENEFIT_KINDS
    ]


def _applicable_shop_benefits(catalog: Catalog, offers: Sequence[CatalogOffer]) -> list[pricing.Benefit]:
    sellers = {o.offer.shop for o in offers}
    return [b for b in catalog.shop_benefits if b.shop is None or b.shop in sellers]


def _build_deal(
    catalog: Catalog,
    product: Product,
    offers: Sequence[CatalogOffer],
    profile: Profile,
    today: date,
    thresholds: pricing.SavingThresholds = pricing.SavingThresholds(),
) -> DealCard:
    options = pricing.rank_ways_to_buy(
        [o.offer for o in offers],
        catalog.deals,
        catalog.shop_benefits,
        profile.held_benefit_ids,
        catalog.stacking_rules,
    )
    days = {(o.offer.shop, o.offer.product_id): o.delivery_days for o in offers}

    def total(option: pricing.PricedOption) -> ShopTotal:
        shop = option.offer.shop
        return ShopTotal(
            shop=shop,
            url=catalog.shop(shop).url,
            total_cost=option.total_cost,
            arrives_on=today + timedelta(days=days[(shop, option.offer.product_id)]),
            found_on=option.offer.found_on,
        )

    best, *rest = options
    others = tuple(total(o) for o in rest)
    if rest:
        saving = pricing.saving_between(best.total_cost, rest[0].total_cost)
        big = pricing.is_big_saving(saving, rest[0].total_cost, thresholds.share, thresholds.amount)
    else:
        saving, big = Decimal("0"), False
    return DealCard(
        product=product_ref(product),
        best=total(best),
        breakdown=best.breakdown,
        unconfirmed_stacking=best.unconfirmed_stacking,
        chips=(f"Cheapest of {len(options)} shops", *benefit_chips(best.breakdown)),
        shops_checked=len(options),
        runner_up=others[0] if others else None,
        others=others,
        currency=catalog.currency,
        saving=saving,
        big_saving=big,
    )


def deal_search(
    catalog: Catalog,
    product_query: str,
    profile: Profile,
    today: date,
    thresholds: pricing.SavingThresholds = pricing.SavingThresholds(),
) -> DealCard | QuestionCard | None:
    """Best way to buy one product; asks about shop benefits first when the level says so."""
    product = catalog.find_product(product_query)
    if product is None:
        return None
    offers = catalog.offers_for(product.id)
    if not offers:
        return None
    if not profile.benefits_answered and profile.assumption_level <= _ASK_AT_OR_BELOW:
        benefits = _applicable_shop_benefits(catalog, offers)
        if benefits:
            choices = tuple(
                QuestionChoice(f"I have a {b.name.lower()}", (b.id,)) for b in benefits
            )
            return QuestionCard(
                product=product_ref(product),
                choices=(*choices, QuestionChoice("No discounts", ())),
            )
    return _build_deal(catalog, product, offers, profile, today, thresholds)


def parse_budget(text: str) -> Decimal | None:
    """Read a budget such as "under €300" or "<300" from text. Parsing, not price math."""
    match = _BUDGET.search(text)
    return Decimal(match.group(1).replace(",", ".")) if match else None


@dataclass(frozen=True)
class _Metric:
    id: str
    label: str
    max: int
    unit: str | None
    chip_noun: str | None  # what a valued chip is about, e.g. "battery"; from the catalog


def _choose_metrics(catalog: Catalog, category: str, need: str) -> list[_Metric]:
    spec = catalog.categories[category]
    defs = cast("dict[str, dict[str, object]]", spec["metrics"])
    need_metrics = cast("dict[str, list[str]]", spec["need_metrics"])
    lowered = need.casefold()
    ids = cast("list[str]", spec["default_metrics"])
    for word, word_ids in need_metrics.items():  # JSON order: first match wins
        if word.casefold() in lowered:
            ids = word_ids
            break
    return [
        _Metric(
            i,
            cast("str", defs[i]["label"]),
            cast("int", defs[i]["max"]),
            cast("str | None", defs[i].get("unit")),
            cast("str | None", defs[i].get("chip_noun")),
        )
        for i in ids
    ]


def _metric_chips(product: Product, metrics: Sequence[_Metric]) -> list[str]:
    chips: list[str] = []
    for m in metrics:
        value = product.metrics[m.id]
        if m.unit is not None:
            chips.append(f"{value} {m.unit} {m.chip_noun or m.label}")
        elif value >= m.max:
            chips.append(f"Top {m.label}")
        elif value == m.max - 1:
            chips.append(f"Good {m.label}")
    return chips[:_MAX_METRIC_CHIPS]


def _reason(
    product: Product, products: Sequence[Product], metrics: Sequence[_Metric], over_budget: bool
) -> str:
    if over_budget:
        return "Over your budget"
    for m in metrics:
        if product.metrics[m.id] == max(p.metrics[m.id] for p in products):
            return f"Best {m.label} in this list"
    return "Balanced choice within budget"


def discover(
    catalog: Catalog,
    need: str,
    budget: Decimal | None,
    profile: Profile,
    today: date,
    thresholds: pricing.SavingThresholds = pricing.SavingThresholds(),
) -> CompareCard | None:
    """Compare the products of the category named in `need`, scored on the needed metrics."""
    category = catalog.find_category(need)
    if category is None:
        return None
    metrics = _choose_metrics(catalog, category, need)
    deals = {
        p.id: _build_deal(catalog, p, catalog.offers_for(p.id), profile, today, thresholds)
        for p in catalog.products
        if p.category == category and catalog.offers_for(p.id)
    }
    products = [p for p in catalog.products if p.id in deals]

    def over(p: Product) -> bool:
        return budget is not None and deals[p.id].best.total_cost > budget

    def score(p: Product) -> Fraction:
        return sum((Fraction(p.metrics[m.id], m.max) for m in metrics), Fraction(0)) / len(metrics)

    fits = [p for p in products if not over(p)]
    best_fit = min(fits, key=lambda p: (-score(p), deals[p.id].best.total_cost), default=None)
    items = [
        CompareItem(
            product=product_ref(p),
            chips=(*_metric_chips(p, metrics), *(("Over budget",) if over(p) else ())),
            total_cost=deals[p.id].best.total_cost,
            shop=deals[p.id].best.shop,
            best_fit=p is best_fit,
            over_budget=over(p),
            reason=_reason(p, products, metrics, over(p)),
            deal=deals[p.id],
        )
        for p in products
    ]
    items.sort(key=lambda i: (not i.best_fit, i.total_cost))
    return CompareCard(
        need=need,
        budget=budget,
        metrics=tuple(m.label for m in metrics),
        items=tuple(items),
        currency=catalog.currency,
    )
