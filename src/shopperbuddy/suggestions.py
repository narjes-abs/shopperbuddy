"""Suggestion chips for Home: ready-made messages built from the catalog (UX 04)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from shopperbuddy import pricing
from shopperbuddy.catalog import Catalog
from shopperbuddy.profile import Profile

MAX_SUGGESTIONS = 4
MAX_LENGTH = 40


@dataclass(frozen=True)
class Suggestion:
    id: str
    text: str

    @property
    def label(self) -> str:
        return self.text


def _saving(catalog: Catalog, product_id: str, profile: Profile) -> Decimal:
    """The deal card's saving: best total against the next-best shop's total (0 with one shop)."""
    options = pricing.rank_ways_to_buy(
        [o.offer for o in catalog.offers_for(product_id)],
        catalog.deals,
        catalog.shop_benefits,
        profile.held_benefit_ids,
        catalog.stacking_rules,
    )
    if len(options) < 2:
        return Decimal("0")
    return pricing.saving_between(options[0].total_cost, options[1].total_cost)


def build_suggestions(catalog: Catalog, profile: Profile) -> list[Suggestion]:
    """One Deal search example, then one Discovery example per category, at most four.

    The deal example is the product with the largest saving for this profile (ties: name).
    Categories come largest first (ties: name). An item over 40 characters is left out.
    """
    items: list[Suggestion] = []
    if catalog.products:
        top = min(catalog.products, key=lambda p: (-_saving(catalog, p.id, profile), p.name))
        items.append(Suggestion(f"deal-{top.id}", f"Best price for {top.name}"))
    sizes = Counter(p.category for p in catalog.products)
    for category in sorted(sizes, key=lambda c: (-sizes[c], c)):
        items.append(Suggestion(f"choose-{category}", f"Help me choose {category}"))
    return [s for s in items if len(s.text) <= MAX_LENGTH][:MAX_SUGGESTIONS]
