"""Pricing module: total cost of each way to buy a product, in plain code (ADR 0002).

The language model never does price arithmetic. It calls this module and reports
what comes back.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from enum import StrEnum
from itertools import combinations
from typing import Literal

BenefitKind = Literal["coupon", "cashback", "points"]
Stacking = Literal["allowed", "disallowed", "unknown"]

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Offer:
    """A shop's price and terms for one product at a point in time."""

    product_id: str
    shop: str
    price: Decimal
    shipping: Decimal
    found_on: date


@dataclass(frozen=True)
class Benefit:
    """A deal or an account benefit that can lower the total cost.

    `shop` is the shop it applies at; None means every shop (a card's points). `partners`, when given, are the
    only shops it applies at (a loyalty program such as PAYBACK). A coupon takes `amount` off the price.
    Cashback pays back `rate` (0.05 is 5%) of the price after coupons, without
    shipping. Points earn `rate` points per 1.00 of that same amount, whole
    points only, each worth `point_value`.
    """

    id: str
    name: str
    kind: BenefitKind
    shop: str | None
    amount: Decimal = Decimal("0")
    rate: Decimal = Decimal("0")
    point_value: Decimal = Decimal("0")
    partners: frozenset[str] = frozenset()

    def applies_at(self, shop: str) -> bool:
        """At a partner shop, else at its own shop, or anywhere when it names no shop."""
        if self.partners:
            return shop in self.partners
        return self.shop is None or self.shop == shop


@dataclass(frozen=True)
class StackingRule:
    """Ids of the benefits this benefit may be combined with on one purchase."""

    stacks_with: frozenset[str]


class StepKind(StrEnum):
    """What a breakdown step is, so callers never parse its label."""

    PRICE = "price"
    COUPON = "coupon"
    SHIPPING = "shipping"
    CASHBACK = "cashback"
    POINTS = "points"


@dataclass(frozen=True)
class BreakdownStep:
    """One line of the "How?" view: what was applied and its signed amount.

    `benefit` is the benefit's own name (with the points earned, for points); empty for price and shipping.
    """

    description: str
    amount: Decimal
    kind: StepKind
    benefit: str = ""
    # The id of the benefit this step applied; read by code, never from the label text.
    benefit_id: str | None = field(default=None, compare=False)


@dataclass(frozen=True)
class PricedOption:
    """One way to buy: an offer, the steps applied in order, and the total cost."""

    offer: Offer
    total_cost: Decimal
    breakdown: tuple[BreakdownStep, ...]
    unconfirmed_stacking: bool


def rank_ways_to_buy(
    offers: Sequence[Offer],
    deals: Sequence[Benefit],
    shop_benefits: Sequence[Benefit],
    held_benefit_ids: Iterable[str],
    stacking_rules: Mapping[str, StackingRule],
) -> list[PricedOption]:
    """Return one priced option per offer, cheapest total cost first.

    Equal totals rank the more recently found offer first, then shop name.

    For each offer, every combination of the benefits that apply at its shop
    is tried, and the cheapest combination the stacking rules allow is kept.
    """
    held = set(held_benefit_ids)
    # Deals are open to anyone; a shop benefit counts only if the shopper holds it.
    benefits = [*deals, *(b for b in shop_benefits if b.id in held)]
    options = [_best_option(o, benefits, stacking_rules) for o in offers]
    # Ties: the more recently found offer first, then shop name A to Z.
    return sorted(
        options,
        key=lambda o: (o.total_cost, -o.offer.found_on.toordinal(), o.offer.shop),
    )


def _best_option(
    offer: Offer,
    benefits: Sequence[Benefit],
    stacking_rules: Mapping[str, StackingRule],
) -> PricedOption:
    """Cheapest confirmed combination; flag it if an unconfirmed one is cheaper."""
    candidates = [b for b in benefits if b.applies_at(offer.shop)]
    # shortcut: tries all 2^n combinations, fine for the handful of benefits one
    # offer has; switch to pruning by stacking rules if n grows past ~15.
    best: PricedOption | None = None
    best_unconfirmed_total: Decimal | None = None
    for size in range(len(candidates) + 1):
        for combo in combinations(candidates, size):
            stacking = _stacking(combo, stacking_rules)
            if stacking == "disallowed":
                continue
            option = _price(offer, combo)
            if stacking == "unknown":
                if best_unconfirmed_total is None or option.total_cost < best_unconfirmed_total:
                    best_unconfirmed_total = option.total_cost
            elif best is None or option.total_cost < best.total_cost:
                best = option
    if best is None:  # cannot happen: the empty combination has no pairs to refuse
        raise RuntimeError("no allowed combination, not even the empty one")
    if best_unconfirmed_total is not None and best_unconfirmed_total < best.total_cost:
        return replace(best, unconfirmed_stacking=True)
    return best


def _stacking(combo: Sequence[Benefit], stacking_rules: Mapping[str, StackingRule]) -> Stacking:
    """A combination is allowed only if every pair is confirmed by both rules.

    A missing rule is unknown, never allowed. A known refusal beats an unknown.
    """
    result: Stacking = "allowed"
    for a, b in combinations(combo, 2):
        pair = _pair_stacking(a, b, stacking_rules)
        if pair == "disallowed":
            return "disallowed"
        if pair == "unknown":
            result = "unknown"
    return result


def _pair_stacking(a: Benefit, b: Benefit, stacking_rules: Mapping[str, StackingRule]) -> Stacking:
    answers = [
        None if rule is None else other.id in rule.stacks_with
        for rule, other in ((stacking_rules.get(a.id), b), (stacking_rules.get(b.id), a))
    ]
    if False in answers:
        return "disallowed"
    if None in answers:
        return "unknown"
    return "allowed"


def _price(offer: Offer, combo: Sequence[Benefit]) -> PricedOption:
    """Apply benefits in a fixed order: price, coupons, shipping, cashback, points."""
    steps = [BreakdownStep(f"Price at {offer.shop}", offer.price, StepKind.PRICE)]
    paid_for_product = offer.price
    for b in combo:
        if b.kind == "coupon":
            off = min(b.amount, paid_for_product)  # a coupon cannot go below zero
            steps.append(BreakdownStep(f"Coupon {b.name}", -off, StepKind.COUPON, b.name, b.id))
            paid_for_product -= off
    steps.append(BreakdownStep("Shipping", offer.shipping, StepKind.SHIPPING))
    for b in combo:
        if b.kind == "cashback":
            back = _round_saving_down(paid_for_product * b.rate)
            steps.append(BreakdownStep(f"Cashback {b.name}", -back, StepKind.CASHBACK, b.name, b.id))
    for b in combo:
        if b.kind == "points":
            points = int(paid_for_product * b.rate)  # whole points, never rounded up
            worth = _round_saving_down(points * b.point_value)
            label = f"{b.name} ({points} points)"
            steps.append(BreakdownStep(f"Points {label}", -worth, StepKind.POINTS, label, b.id))
    total = sum((step.amount for step in steps), Decimal("0"))
    return PricedOption(
        offer=offer, total_cost=total, breakdown=tuple(steps), unconfirmed_stacking=False
    )


def _round_saving_down(saving: Decimal) -> Decimal:
    """Round a saving down to the cent, so a saving is never overstated."""
    return saving.quantize(CENT, rounding=ROUND_DOWN)


def format_money(amount: Decimal) -> str:
    """The one way money is written for the shopper: plain digits, two decimals, no symbol.

    Rounds half up (0.005 gives 0.01); the old `f"{x:.2f}"` rounded half to even.
    """
    return f"{amount.quantize(CENT, rounding=ROUND_HALF_UP):.2f}"


def display_saving(saving: Decimal) -> Decimal:
    """A saving as it may be shown: rounded down to the cent, and 0 when under 1.00."""
    shown = _round_saving_down(saving)
    return shown if shown >= 1 else Decimal("0")


@dataclass(frozen=True)
class SavingThresholds:
    """When a saving counts as big: a share of the runner-up total, or a flat amount.

    Both bounds are inclusive.
    """

    share: Decimal = Decimal("0.15")
    amount: Decimal = Decimal("50")
    runner_up_margin: Decimal = Decimal("30")  # show the runner-up only within this gap (inclusive)


def saving_between(best: Decimal, next_best: Decimal) -> Decimal:
    """What the shopper saves by taking the best total instead of the runner-up."""
    return next_best - best


def is_big_saving(saving: Decimal, next_best: Decimal, share: Decimal, amount: Decimal) -> bool:
    """True when `saving` is at least `share` of `next_best`, or at least `amount`."""
    if saving <= 0:
        return False
    return saving >= next_best * share or saving >= amount


def saving_part(saving: Decimal, reference: Decimal, thresholds: SavingThresholds) -> Decimal:
    """The saving part of a trend score, from 0 to 1.

    The larger of the saving's share of `reference` divided by `thresholds.share`, and the
    saving divided by `thresholds.amount`, capped at 1. No saving or no reference gives 0.
    """
    if saving <= 0 or reference <= 0:
        return Decimal(0)
    ratios = []
    if thresholds.share > 0:
        ratios.append(saving / reference / thresholds.share)
    if thresholds.amount > 0:
        ratios.append(saving / thresholds.amount)
    return min(Decimal(1), max(ratios, default=Decimal(1)))


def saving_against(reference: Decimal, price: Decimal) -> Decimal:
    """What the shopper saves against a reference price (a list price): reference minus price."""
    return reference - price


def saving_share(saving: Decimal, reference: Decimal) -> Decimal:
    """The saving as a share of `reference`, rounded down to 2 places (0.47 is 47 %); 0 without a reference."""
    if saving <= 0 or reference <= 0:
        return Decimal(0)
    return (saving / reference).quantize(Decimal("0.01"), rounding=ROUND_DOWN)


def total_cost(price: Decimal, delivery: Decimal) -> Decimal:
    """An offer's price with its known delivery cost added."""
    return price + delivery


def is_real_saving(saving: Decimal, reference: Decimal, min_amount: Decimal, min_share: Decimal) -> bool:
    """True when `saving` is at least `min_amount` or at least `min_share` of `reference` (both
    inclusive) and still shows as 1.00 or more (a saving under 1.00 is never shown, so it never counts)."""
    if display_saving(saving) < 1:
        return False
    return saving >= min_amount or saving >= reference * min_share
