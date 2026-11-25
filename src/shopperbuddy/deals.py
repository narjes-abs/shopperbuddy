"""Deal search and discovery: pure functions over the sample catalog, no LLM.

Prices and totals come from `pricing.rank_ways_to_buy` (ADR 0002); this module
only picks offers, shapes cards and scores products.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from types import MappingProxyType
from typing import cast

from shopperbuddy import pricing
from shopperbuddy.cards import (
    CompareCard,
    CompareItem,
    BenefitRow,
    DealCard,
    OfferRow,
    ProductDetail,
    ProductRef,
    QuestionCard,
    QuestionChoice,
    ShopTotal,
)
from shopperbuddy.catalog import Catalog, CatalogOffer, Product
from shopperbuddy.deal_stages import catalog_sources, staged_search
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
        f"{step.benefit} {MINUS}{pricing.format_money(abs(step.amount))}"
        for step in breakdown
        if step.kind in _BENEFIT_KINDS
    ]


def _applicable_shop_benefits(catalog: Catalog, offers: Sequence[CatalogOffer]) -> list[pricing.Benefit]:
    sellers = {o.offer.shop for o in offers}
    return [b for b in catalog.shop_benefits if any(b.applies_at(s) for s in sellers)]


def _rank(
    catalog: Catalog, offers: Sequence[CatalogOffer], profile: Profile
) -> list[pricing.PricedOption]:
    return pricing.rank_ways_to_buy(
        [o.offer for o in offers],
        catalog.deals,
        catalog.shop_benefits,
        profile.held_benefit_ids,
        catalog.stacking_rules,
    )


def _arrives_on(offer: CatalogOffer, today: date) -> date | None:
    return None if offer.delivery_days is None else today + timedelta(days=offer.delivery_days)


def _build_deal(
    catalog: Catalog,
    product: Product,
    offers: Sequence[CatalogOffer],
    profile: Profile,
    today: date,
    thresholds: pricing.SavingThresholds = pricing.SavingThresholds(),
    options: list[pricing.PricedOption] | None = None,
    shops_priced: int | None = None,
) -> DealCard:
    """The deal card; pass `options` (from `_rank`) to reuse one ranking. `shops_priced` counts
    every shop the price stage found, when only the cheapest went on (see `deal_stages`)."""
    options = options or _rank(catalog, offers, profile)
    by_offer = {o.offer: o for o in offers}

    def total(option: pricing.PricedOption) -> ShopTotal:
        offer = by_offer[option.offer]
        return ShopTotal(
            shop=option.offer.shop,
            url=catalog.offer_url(offer),
            total_cost=option.total_cost,
            arrives_on=_arrives_on(offer, today),
            found_on=option.offer.found_on,
            shipping_confirmed=offer.shipping_known,
        )

    best, *rest = options
    others = tuple(total(o) for o in rest)
    if rest:
        saving = pricing.saving_between(best.total_cost, rest[0].total_cost)
        close = saving <= thresholds.runner_up_margin
        big = pricing.is_big_saving(saving, rest[0].total_cost, thresholds.share, thresholds.amount)
    else:
        saving, big, close = Decimal("0"), False, False
    return DealCard(
        product=product_ref(product),
        best=total(best),
        breakdown=best.breakdown,
        unconfirmed_stacking=best.unconfirmed_stacking,
        chips=(f"Cheapest of {shops_priced or len(options)} shops checked", *benefit_chips(best.breakdown)),
        shops_checked=shops_priced or len(options),
        runner_up=others[0] if close else None,
        others=others,
        currency=catalog.currency,
        saving=saving,
        big_saving=big,
        sample=catalog.sample and all(o.source == "sample" for o in offers),  # looked-up offers are real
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
    return total_cost_for(catalog, product, profile, today, thresholds)


def pending_benefits_question(
    catalog: Catalog, product: Product, profile: Profile
) -> list[pricing.Benefit]:
    """The shop benefits to ask about before a deal: empty when no question is due. Ask when a
    shop that sells the product has an account benefit, the shopper has not answered and the
    assumption level is low."""
    if profile.benefits_answered or profile.assumption_level > _ASK_AT_OR_BELOW:
        return []
    return list(_applicable_shop_benefits(catalog, catalog.offers_for(product.id)))


def total_cost_for(
    catalog: Catalog,
    product: Product,
    profile: Profile,
    today: date,
    thresholds: pricing.SavingThresholds = pricing.SavingThresholds(),
) -> DealCard | QuestionCard | None:
    """The deal card (or the benefits question) for a product already found; None without offers."""
    offers = catalog.offers_for(product.id)
    if not offers:
        return None
    benefits = pending_benefits_question(catalog, product, profile)
    if benefits:
        choices = tuple(QuestionChoice(f"I have a {b.name.lower()}", (b.id,)) for b in benefits)
        return QuestionCard(
            product=product_ref(product),
            choices=(*choices, QuestionChoice("No discounts", ())),
        )
    prices, benefits_sources = catalog_sources(catalog)
    held_names = (*profile.bank_providers, *profile.memberships, *profile.contracts)
    staged = staged_search(
        product.id, prices, benefits_sources, profile.held_benefit_ids, catalog.stacking_rules,
        held_names=held_names,
    )
    if staged is None:
        return None
    return _build_deal(
        catalog, product, staged.offers, profile, today, thresholds, staged.options, staged.shops_priced
    )


_THOUSANDS = re.compile(r"(?<=\d)[,.](?=\d{3}(?!\d))")
_AMOUNT = re.compile(r"\d+(?:[.,]\d+)?")


def parse_amount(text: str) -> Decimal | None:
    """The first amount in a budget as the model wrote it ("300", "€300", "under €300",
    "1,000 EUR"), or None when it holds none. Parsing, not price math."""
    match = _AMOUNT.search(_THOUSANDS.sub("", text))
    return Decimal(match.group(0).replace(",", ".")) if match else None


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


def _choose_metrics(
    catalog: Catalog, category: str, need: str, default_metrics: Mapping[str, Sequence[str]]
) -> list[_Metric]:
    spec = catalog.categories[category]
    defs = cast("dict[str, dict[str, object]]", spec["metrics"])
    need_metrics = cast("dict[str, list[str]]", spec["need_metrics"])
    lowered = need.casefold()
    ids = list(default_metrics.get(category) or defs)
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


class UnknownMetric(ValueError):
    """The shopper named a metric the category does not have (or none at all)."""

    def __init__(self, available: Sequence[str]) -> None:
        super().__init__("unknown metric")
        self.available = tuple(available)


def check_default_metrics(catalog: Catalog, default_metrics: Mapping[str, Sequence[str]]) -> None:
    """Raise a ValueError naming the setting when the config names a category or metric id the
    catalog lacks (so a typo fails at startup, not in the middle of a turn)."""
    for category, ids in default_metrics.items():
        setting = f"[discovery.default_metrics] {category} (discovery.default_metrics.{category})"
        if category not in catalog.categories:
            raise ValueError(f"{setting}: the catalog has no category '{category}'")
        known = cast("dict[str, object]", catalog.categories[category]["metrics"])
        missing = [i for i in ids if i not in known]
        if missing:
            raise ValueError(f"{setting}: the catalog has no metric {missing} for '{category}'")


def _all_metrics(catalog: Catalog, category: str) -> list[_Metric]:
    defs = cast("dict[str, dict[str, object]]", catalog.categories[category]["metrics"])
    return [
        _Metric(
            i,
            cast("str", d["label"]),
            cast("int", d["max"]),
            cast("str | None", d.get("unit")),
            cast("str | None", d.get("chip_noun")),
        )
        for i, d in defs.items()
    ]


def _pick_metrics(catalog: Catalog, category: str, names: Sequence[str]) -> list[_Metric]:
    known = _all_metrics(catalog, category)
    picked: list[_Metric] = []
    for name in names:
        wanted = name.strip().casefold().replace("_", " ")
        found = next(
            (m for m in known if wanted in (m.label.casefold(), m.id.replace("_", " "))), None
        )
        if found is None:
            raise UnknownMetric([m.label for m in known])
        if found not in picked:
            picked.append(found)
    if not picked:
        raise UnknownMetric([m.label for m in known])
    return picked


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
    metrics_wanted: Sequence[str] | None = None,
    default_metrics: Mapping[str, Sequence[str]] = MappingProxyType({}),
    looked_up: Sequence[Product] | None = None,
) -> CompareCard | None:
    """Compare the products of the category named in `need`, scored on the needed metrics.

    When `need` names no catalog category, `looked_up` (products an open-catalog lookup found)
    are compared instead, by Total cost only: they have no metrics, so no score is made up.

    `metrics_wanted` (labels or ids) replaces the metrics chosen from the need: how a shopper
    adds or drops a metric mid-conversation. `default_metrics` (from the config) says what to judge
    a category by when the need names none; without it every metric of the category counts. Unknown or no names raise `UnknownMetric`.
    """
    category = catalog.find_category(need)
    if category is None and looked_up is None:
        return None
    if category is None:  # general lookup: products found by a lookup, compared by Total cost only
        metrics: list[_Metric] = []
        candidates = list(looked_up or ())
    else:
        metrics = _choose_metrics(catalog, category, need, default_metrics)
        if metrics_wanted is not None:
            metrics = _pick_metrics(catalog, category, metrics_wanted)
        candidates = [p for p in catalog.products if p.category == category]
    deals = {
        p.id: _build_deal(catalog, p, catalog.offers_for(p.id), profile, today, thresholds)
        for p in candidates
        if catalog.offers_for(p.id)
    }
    products = [p for p in candidates if p.id in deals]

    def over(p: Product) -> bool:
        return budget is not None and deals[p.id].best.total_cost > budget

    def score(p: Product) -> Fraction:
        if not metrics:
            return Fraction(0)  # no metrics: the lowest Total cost is the best fit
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
            reason=_reason(p, products, metrics, over(p)) if metrics else (
                "Lowest total cost in this list" if p is best_fit else "Over your budget" if over(p) else "Compared by total cost"
            ),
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
        sample=catalog.sample and category is not None,
    )


def product_detail(
    catalog: Catalog,
    product_id: str,
    profile: Profile,
    today: date,
    thresholds: pricing.SavingThresholds = pricing.SavingThresholds(),
) -> ProductDetail | None:
    """Everything the product page shows for today's profile; None for an unknown id.

    Totals come from `pricing.rank_ways_to_buy`; the question step of `deal_search` is skipped.
    """
    product = next((p for p in catalog.products if p.id == product_id), None)
    if product is None:
        return None
    offers = catalog.offers_for(product.id)
    if not offers:
        return None
    options = _rank(catalog, offers, profile)
    by_offer = {o.offer: o for o in offers}
    rows = tuple(
        OfferRow(
            shop=o.offer.shop,
            url=catalog.offer_url(by_offer[o.offer]),
            price=o.offer.price,
            shipping=o.offer.shipping,
            total_cost=o.total_cost,
            arrives_on=_arrives_on(by_offer[o.offer], today),
            found_on=o.offer.found_on,
            is_best=i == 0,
            shipping_confirmed=by_offer[o.offer].shipping_known,
        )
        for i, o in enumerate(options)
    )
    used = {s.benefit_id for s in options[0].breakdown if s.benefit_id is not None}
    sellers = {o.offer.shop for o in offers}
    held = set(profile.held_benefit_ids)
    benefits = tuple(
        BenefitRow(
            id=b.id,
            name=b.name,
            kind=kind,
            shop=b.shop,
            held=None if kind == "deal" else b.id in held,
            applied=b.id in used,
        )
        for kind, group in (("deal", catalog.deals), ("shop_benefit", catalog.shop_benefits))
        for b in group
        if any(b.applies_at(s) for s in sellers)
    )
    prompts: list[dict[str, str]] = []
    if not profile.benefits_answered and any(b.kind == "shop_benefit" for b in benefits):
        prompts.append(
            {
                "id": "my_discounts",
                "label": "Do my discounts apply?",
                "text": f"Best price for {product.name} with my discounts",
            }
        )
    if sum(1 for p in catalog.products if p.category == product.category and p.id != product.id) >= 2:
        prompts.append(
            {
                "id": "alternatives",
                "label": "Cheaper alternatives?",
                "text": f"Cheaper alternatives to {product.name}",
            }
        )
    return ProductDetail(
        product=product_ref(product),
        deal=_build_deal(catalog, product, offers, profile, today, thresholds, options),
        offers=rows,
        benefits=benefits,
        prompts=tuple(prompts),
    )
