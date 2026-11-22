"""Pricing module, tested directly (spec Seam 2, ADR 0002)."""

from datetime import date
from decimal import Decimal

import pytest

from shopperbuddy import pricing
from shopperbuddy.pricing import (
    Benefit,
    BreakdownStep,
    Offer,
    SavingThresholds,
    StackingRule,
    StepKind,
    is_big_saving,
    rank_ways_to_buy,
    saving_between,
)

FOUND = date(2026, 11, 20)


def offer(shop: str, price: str, shipping: str = "0", found_on: date = FOUND) -> Offer:
    return Offer(
        product_id="vac-1",
        shop=shop,
        price=Decimal(price),
        shipping=Decimal(shipping),
        found_on=found_on,
    )


def test_single_offer_total_cost_is_its_price() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00")],
        deals=[],
        shop_benefits=[],
        held_benefit_ids=set(),
        stacking_rules={},
    )

    assert len(options) == 1
    assert options[0].offer.shop == "Alpha"
    assert options[0].total_cost == Decimal("100.00")


def test_shipping_is_added_and_cheapest_total_ranks_first() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00", shipping="10.00"), offer("Beta", "105.00")],
        deals=[],
        shop_benefits=[],
        held_benefit_ids=set(),
        stacking_rules={},
    )

    assert [(o.offer.shop, o.total_cost) for o in options] == [
        ("Beta", Decimal("105.00")),
        ("Alpha", Decimal("110.00")),
    ]


def coupon(benefit_id: str, shop: str, amount: str) -> Benefit:
    return Benefit(id=benefit_id, name=benefit_id, kind="coupon", shop=shop, amount=Decimal(amount))


def test_coupon_lowers_total_and_breakdown_lists_each_item_in_order() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00", shipping="10.00"), offer("Beta", "100.00")],
        deals=[coupon("ALPHA15", shop="Alpha", amount="15.00")],
        shop_benefits=[],
        held_benefit_ids=set(),
        stacking_rules={},
    )

    best = options[0]
    assert best.offer.shop == "Alpha"
    assert best.total_cost == Decimal("95.00")
    assert best.breakdown == (
        BreakdownStep("Price at Alpha", Decimal("100.00"), StepKind.PRICE),
        BreakdownStep("Coupon ALPHA15", Decimal("-15.00"), StepKind.COUPON, "ALPHA15"),
        BreakdownStep("Shipping", Decimal("10.00"), StepKind.SHIPPING),
    )
    assert options[1].offer.shop == "Beta"
    assert options[1].total_cost == Decimal("100.00")


def cashback(benefit_id: str, shop: str, rate: str) -> Benefit:
    return Benefit(id=benefit_id, name=benefit_id, kind="cashback", shop=shop, rate=Decimal(rate))


def stacks(*benefit_ids: str) -> StackingRule:
    return StackingRule(stacks_with=frozenset(benefit_ids))


def test_coupon_plus_cashback_when_rules_allow_both() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00", shipping="10.00")],
        deals=[coupon("ALPHA15", shop="Alpha", amount="15.00")],
        shop_benefits=[cashback("CB5", shop="Alpha", rate="0.05")],
        held_benefit_ids={"CB5"},
        stacking_rules={"ALPHA15": stacks("CB5"), "CB5": stacks("ALPHA15")},
    )

    best = options[0]
    # Cashback is 5% of what is paid for the product after coupons: 5% of 85.00.
    assert best.total_cost == Decimal("90.75")
    assert best.breakdown == (
        BreakdownStep("Price at Alpha", Decimal("100.00"), StepKind.PRICE),
        BreakdownStep("Coupon ALPHA15", Decimal("-15.00"), StepKind.COUPON, "ALPHA15"),
        BreakdownStep("Shipping", Decimal("10.00"), StepKind.SHIPPING),
        BreakdownStep("Cashback CB5", Decimal("-4.25"), StepKind.CASHBACK, "CB5"),
    )
    assert best.unconfirmed_stacking is False


def test_two_coupons_that_do_not_stack_are_never_combined() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00")],
        deals=[
            coupon("TEN", shop="Alpha", amount="10.00"),
            coupon("FIFTEEN", shop="Alpha", amount="15.00"),
        ],
        shop_benefits=[],
        held_benefit_ids=set(),
        stacking_rules={"TEN": stacks(), "FIFTEEN": stacks()},
    )

    best = options[0]
    assert best.total_cost == Decimal("85.00")
    assert best.breakdown == (
        BreakdownStep("Price at Alpha", Decimal("100.00"), StepKind.PRICE),
        BreakdownStep("Coupon FIFTEEN", Decimal("-15.00"), StepKind.COUPON, "FIFTEEN"),
        BreakdownStep("Shipping", Decimal("0"), StepKind.SHIPPING),
    )
    assert best.unconfirmed_stacking is False


def test_unknown_stacking_rule_gives_safe_best_case_and_flag() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00")],
        deals=[coupon("ALPHA15", shop="Alpha", amount="15.00")],
        shop_benefits=[cashback("CB10", shop="Alpha", rate="0.10")],
        held_benefit_ids={"CB10"},
        # CB10 has no stacking rule, so combining it with ALPHA15 is unconfirmed.
        stacking_rules={"ALPHA15": stacks("CB10")},
    )

    best = options[0]
    # Safe best case: the coupon alone (85.00), not coupon plus cashback (76.50).
    assert best.total_cost == Decimal("85.00")
    assert best.unconfirmed_stacking is True


def test_known_refusal_beats_unknown_rule_so_no_flag() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00")],
        deals=[coupon("ALPHA15", shop="Alpha", amount="15.00")],
        shop_benefits=[cashback("CB10", shop="Alpha", rate="0.10")],
        held_benefit_ids={"CB10"},
        # ALPHA15 says it stacks with nothing, so CB10's missing rule changes nothing.
        stacking_rules={"ALPHA15": stacks()},
    )

    assert options[0].total_cost == Decimal("85.00")
    assert options[0].unconfirmed_stacking is False


def test_shop_benefit_the_shopper_does_not_hold_is_ignored() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00")],
        deals=[coupon("ALPHA15", shop="Alpha", amount="15.00")],
        shop_benefits=[cashback("CB10", shop="Alpha", rate="0.10")],
        held_benefit_ids=set(),
        # CB10's rule is unknown, but it is not held, so it raises no flag either.
        stacking_rules={"ALPHA15": stacks("CB10")},
    )

    best = options[0]
    assert best.total_cost == Decimal("85.00")
    assert best.breakdown == (
        BreakdownStep("Price at Alpha", Decimal("100.00"), StepKind.PRICE),
        BreakdownStep("Coupon ALPHA15", Decimal("-15.00"), StepKind.COUPON, "ALPHA15"),
        BreakdownStep("Shipping", Decimal("0"), StepKind.SHIPPING),
    )
    assert best.unconfirmed_stacking is False


def test_points_are_valued_in_money_and_never_overstated() -> None:
    loyalty = Benefit(
        id="LOYAL",
        name="LOYAL",
        kind="points",
        shop="Alpha",
        rate=Decimal("3"),  # points per 1.00 spent on the product
        point_value=Decimal("0.005"),
    )
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "99.99", shipping="4.99")],
        deals=[],
        shop_benefits=[loyalty],
        held_benefit_ids={"LOYAL"},
        stacking_rules={},
    )

    best = options[0]
    # 99.99 x 3 = 299.97, so 299 whole points; 299 x 0.005 = 1.495, rounded down to 1.49.
    assert best.total_cost == Decimal("103.49")
    assert best.breakdown == (
        BreakdownStep("Price at Alpha", Decimal("99.99"), StepKind.PRICE),
        BreakdownStep("Shipping", Decimal("4.99"), StepKind.SHIPPING),
        BreakdownStep("Points LOYAL (299 points)", Decimal("-1.49"), StepKind.POINTS, "LOYAL (299 points)"),
    )


def test_ties_rank_fresher_offer_first_then_shop_name() -> None:
    fresher = offer("Zeta", "100.00", found_on=date(2026, 11, 21))
    options = rank_ways_to_buy(
        offers=[offer("Beta", "100.00"), offer("Alpha", "100.00"), fresher],
        deals=[],
        shop_benefits=[],
        held_benefit_ids=set(),
        stacking_rules={},
    )

    assert [o.offer.shop for o in options] == ["Zeta", "Alpha", "Beta"]


def test_coupon_larger_than_price_is_capped_at_the_price() -> None:
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "10.00", shipping="5.00")],
        deals=[coupon("BIG", shop="Alpha", amount="25.00")],
        shop_benefits=[],
        held_benefit_ids=set(),
        stacking_rules={},
    )

    best = options[0]
    assert best.total_cost == Decimal("5.00")
    assert best.breakdown == (
        BreakdownStep("Price at Alpha", Decimal("10.00"), StepKind.PRICE),
        BreakdownStep("Coupon BIG", Decimal("-10.00"), StepKind.COUPON, "BIG"),
        BreakdownStep("Shipping", Decimal("5.00"), StepKind.SHIPPING),
    )


def test_held_benefit_with_no_shop_applies_at_every_shop() -> None:
    card_cashback = Benefit(
        id="CARD2", name="CARD2", kind="cashback", shop=None, rate=Decimal("0.02")
    )
    options = rank_ways_to_buy(
        offers=[offer("Alpha", "100.00"), offer("Beta", "101.00")],
        deals=[],
        shop_benefits=[card_cashback],
        held_benefit_ids={"CARD2"},
        stacking_rules={},
    )

    assert [(o.offer.shop, o.total_cost) for o in options] == [
        ("Alpha", Decimal("98.00")),
        ("Beta", Decimal("98.98")),
    ]


def test_saving_between_is_runner_up_minus_best() -> None:
    assert saving_between(Decimal("268.99"), Decimal("300.00")) == Decimal("31.01")


def test_saving_thresholds_default_to_15_percent_or_50() -> None:
    t = SavingThresholds()
    assert (t.share, t.amount) == (Decimal("0.15"), Decimal("50"))


def test_big_saving_share_bound_is_inclusive() -> None:
    t = SavingThresholds()
    runner = Decimal("100.00")
    assert is_big_saving(saving_between(Decimal("85.00"), runner), runner, t.share, t.amount)
    assert not is_big_saving(saving_between(Decimal("85.01"), runner), runner, t.share, t.amount)


def test_big_saving_amount_bound_is_inclusive() -> None:
    t = SavingThresholds()
    runner = Decimal("1000.00")
    assert is_big_saving(Decimal("50.00"), runner, t.share, t.amount)
    assert not is_big_saving(Decimal("49.99"), runner, t.share, t.amount)


def test_zero_saving_is_never_big() -> None:
    assert not is_big_saving(Decimal("0.00"), Decimal("100"), Decimal("0.15"), Decimal("50"))


def test_benefit_steps_carry_the_benefit_id_and_price_and_shipping_none() -> None:
    from shopperbuddy.catalog import load_catalog

    catalog = load_catalog()
    options = rank_ways_to_buy(
        [o.offer for o in catalog.offers_for("sony-wh1000xm5")],
        catalog.deals,
        catalog.shop_benefits,
        (),
        catalog.stacking_rules,
    )
    best = options[0]
    assert best.offer.shop == "AudioHub"
    assert [(s.kind.value, s.benefit_id) for s in best.breakdown] == [
        ("price", None),
        ("coupon", "audiohub-blackweek"),
        ("shipping", None),
    ]


# --- F7.5: the one money formatter and the display rule for savings ---


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        ("0", "0.00"),
        ("0.01", "0.01"),
        ("0.99", "0.99"),
        ("1", "1.00"),
        ("268.9", "268.90"),
        ("-15", "-15.00"),
        ("0.005", "0.01"),
        ("0.004", "0.00"),
        ("99999999.99", "99999999.99"),
    ],
)
def test_format_money_has_two_decimals_and_no_symbol(amount: str, text: str) -> None:
    assert pricing.format_money(Decimal(amount)) == text


@pytest.mark.parametrize(
    ("saving", "shown"),
    [
        ("0", "0"),
        ("0.01", "0"),
        ("0.99", "0"),
        ("1.00", "1.00"),
        ("1.019", "1.01"),
        ("-5", "0"),
        ("99999999.999", "99999999.99"),
    ],
)
def test_display_saving_hides_under_one_and_rounds_down(saving: str, shown: str) -> None:
    assert pricing.display_saving(Decimal(saving)) == Decimal(shown)
