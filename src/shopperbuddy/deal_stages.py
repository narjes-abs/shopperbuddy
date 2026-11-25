"""Staged Deal search: prices first, benefits only for the cheapest shops, then the pricing module.

1. Price stage: every price source is asked for the product; each shop keeps its cheapest offer,
   and only the `top_shops` cheapest (price plus shipping) go on.
2. Benefit stage: every benefit source is asked about each of those shops, never about the rest.
3. The pricing module ranks the ways to buy; the model never does this math (ADR 0002).

The Shopper's free-text names (banks, memberships, contracts) are matched to the account benefits
found in stage 2 by `match_benefits`, the one place that does it. A name that matches nothing is
ignored here and stays in the profile.

The order is fixed here in code. A source with `outside = True` charges one fetch of the turn's
budget per call; when the budget runs out the search stops and ranks what it has. The sample
catalog is the fallback source for both stages until live sources are plugged in.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from langgraph.config import get_config, get_stream_writer

from shopperbuddy import pricing
from shopperbuddy.budget import TurnBudget, TurnSpend
from shopperbuddy.catalog import Catalog, CatalogOffer


class PriceSource(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def outside(self) -> bool: ...

    def offers(self, product_id: str) -> Sequence[CatalogOffer]: ...


class BenefitSource(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def outside(self) -> bool: ...
    @property
    def open_to_all(self) -> bool: ...  # a deal or cashback portal anyone can use; else held only

    def benefits_at(self, shop: str) -> Sequence[pricing.Benefit]: ...


@dataclass(frozen=True)
class CatalogPrices:
    catalog: Catalog
    name: str = "catalog"
    outside: bool = False

    def offers(self, product_id: str) -> Sequence[CatalogOffer]:
        return self.catalog.offers_for(product_id)


@dataclass(frozen=True)
class CatalogBenefits:
    """The catalog's deals (open to all) or its account benefits (held only). It is local data,
    so it returns the whole list; the pricing module keeps the ones that apply at each shop."""

    catalog: Catalog
    open_to_all: bool
    name: str = "catalog"
    outside: bool = False

    def benefits_at(self, shop: str) -> Sequence[pricing.Benefit]:
        return self.catalog.deals if self.open_to_all else self.catalog.shop_benefits


def catalog_sources(catalog: Catalog) -> tuple[list[PriceSource], list[BenefitSource]]:
    return [CatalogPrices(catalog)], [CatalogBenefits(catalog, True), CatalogBenefits(catalog, False)]


_FILLER = frozenset({"card", "club", "membership", "member", "account"})
_MIN_MATCH = 3


def _normalized(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", text.casefold())
    return "".join(w for w in words if w not in _FILLER)


def match_benefits(names: Iterable[str], benefits: Iterable[pricing.Benefit]) -> set[str]:
    """Ids of the benefits a Shopper's free-text names refer to. A name matches a benefit when its
    normalized form (case, punctuation and words like "card" or "club" dropped) equals, or is
    contained in, the normalized benefit id or name, or the reverse. Fragments under 3 characters
    never match; names that match nothing are left out."""
    wanted = {n for n in map(_normalized, names) if len(n) >= _MIN_MATCH}
    found: set[str] = set()
    for benefit in benefits:
        texts = [t for t in map(_normalized, (benefit.id, benefit.name)) if len(t) >= _MIN_MATCH]
        if any(w in t or t in w for w in wanted for t in texts):
            found.add(benefit.id)
    return found


@dataclass(frozen=True)
class StagedResult:
    offers: tuple[CatalogOffer, ...]  # the shops that went on to the benefit stage, cheapest first
    options: list[pricing.PricedOption]  # ranked by the pricing module, best first
    shops_priced: int  # shops found in the price stage
    complete: bool  # False when the budget stopped a stage early


def _turn_spend() -> TurnSpend | None:
    try:
        spend: TurnSpend | None = get_config().get("configurable", {}).get("spend")
    except (RuntimeError, KeyError):  # not inside a graph run (a script or a unit test)
        return None
    return spend


def _report(label: str) -> None:
    """Send a stage label on the run's custom stream (the progress stream shows it)."""
    try:
        get_stream_writer()(("stage", label))
    except (RuntimeError, KeyError):  # no graph run, or a tool called on its own
        pass


def staged_search(
    product_id: str,
    price_sources: Sequence[PriceSource],
    benefit_sources: Sequence[BenefitSource],
    held_benefit_ids: Sequence[str],
    stacking_rules: Mapping[str, pricing.StackingRule],
    spend: TurnSpend | None = None,
    report: Callable[[str], None] = _report,
    held_names: Sequence[str] = (),
) -> StagedResult | None:
    """Run the three stages; None when no price source has an offer. `held_names` are the
    Shopper's free-text names, matched to account benefits after the benefit stage."""
    spend = spend if spend is not None else _turn_spend()
    top_shops = (spend.budget if spend is not None else TurnBudget()).top_shops
    complete = True

    def charge(source: PriceSource | BenefitSource) -> bool:
        return not source.outside or spend is None or spend.take_fetch()

    cheapest: dict[str, CatalogOffer] = {}
    for source in price_sources:
        if not charge(source):
            complete = False
            break
        for found in source.offers(product_id):
            kept = cheapest.get(found.offer.shop)
            if kept is None or _landed(found) < _landed(kept):
                cheapest[found.offer.shop] = found
    if not cheapest:
        return None
    ranked = sorted(cheapest.values(), key=lambda o: (_landed(o), o.offer.shop))
    top = tuple(ranked[:top_shops])
    report(f"Found prices at {len(cheapest)} shops")

    open_benefits: dict[str, pricing.Benefit] = {}
    held_benefits: dict[str, pricing.Benefit] = {}
    for shop in (o.offer.shop for o in top):
        if not complete:
            break
        report(f"Checking benefits for {shop}…")
        for giver in benefit_sources:
            if not charge(giver):
                complete = False
                break
            into = open_benefits if giver.open_to_all else held_benefits
            into.update((b.id, b) for b in giver.benefits_at(shop))

    report("Working out the totals")
    options = pricing.rank_ways_to_buy(
        [o.offer for o in top],
        list(open_benefits.values()),
        list(held_benefits.values()),
        {*held_benefit_ids, *match_benefits(held_names, held_benefits.values())},
        stacking_rules,
    )
    return StagedResult(offers=top, options=options, shops_priced=len(cheapest), complete=complete)


def _landed(offer: CatalogOffer) -> Decimal:
    return pricing.total_cost(offer.offer.price, offer.offer.shipping)
