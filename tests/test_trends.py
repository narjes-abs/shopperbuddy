"""UX 12a: the trend picker (seam 4). Pure function: candidates in, cards and a report out."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.trends import Candidate, Picked, Reference, TrendRules, pick

TODAY = date(2026, 11, 22)
D = Decimal


def rules(**changes: Any) -> TrendRules:
    return replace(TrendRules(household_categories=("food", "energy", "tech", "home", "a", "b", "c", "d")), **changes)


def cand(
    id: str = "x",
    amount: str = "249.00",
    reference: str | None = "299.00",
    kind: str = "list_price",
    trust: str = "0.6",
    featured: bool = True,
    live: bool = True,
    **changes: Any,
) -> Candidate:
    base = Candidate(
        id=id,
        kind="offer" if live else "product",
        title=f"Title {id}",
        category="tech",
        amount=D(amount),
        currency="EUR",
        shop=f"Shop {id}",
        found_on=TODAY,
        expires_at=datetime(2026, 11, 23, tzinfo=UTC),
        reference=None if reference is None else Reference(D(reference), kind),
        trust=D(trust),
        featured=featured,
        live=live,
        household_category="tech",
    )
    return replace(base, **changes)


def run(candidates: list[Candidate], r: TrendRules | None = None) -> Picked:
    return pick(candidates, r or rules(), TODAY)


def result_of(picked: Picked, id: str) -> str:
    return next(line.result for line in picked.report if line.id == id)


def test_deal_feed_with_own_fields_scores_045_and_is_kept() -> None:
    picked = run([cand()])
    (card,) = picked.cards
    assert card.score["total"] == "0.45"
    assert card.reasons[0] == {"kind": "saving", "amount": "50.00", "against": "list_price"}
    assert card.sample is False


def test_saving_20_scores_025_below_floor_and_ending_tomorrow_040_kept() -> None:
    low = run([cand(amount="279.00")])
    assert low.cards == () and result_of(low, "x") == "below_floor"
    soon = run([cand(amount="279.00", ends_on=TODAY + timedelta(days=1))])
    assert soon.cards[0].score["total"] == "0.40"
    assert soon.cards[0].reasons[-1] == {"kind": "ends", "date": "2026-11-23"}


def test_no_reference_is_dropped() -> None:
    picked = run([cand(reference=None)])
    assert picked.cards == () and result_of(picked, "x") == "no_reference_price"


def test_shop_page_and_checked_deal_feed_both_score_060() -> None:
    page = run([cand(amount="59.00", reference="79.00", trust="1.0", featured=False)])
    assert page.cards[0].score["total"] == "0.60"
    feed = run([cand(amount="59.00", reference="79.00", trust="0.8", featured=True)])
    assert feed.cards[0].score["total"] == "0.60"


@pytest.mark.parametrize(
    ("amount", "reference", "kept"),
    [
        ("259.00", "268.99", False),  # saving 9.99, 3.7 %
        ("258.99", "268.99", True),  # saving 10.00
        ("190.00", "200.00", True),  # 10.00 and also 5 %
        ("95.00", "100.00", True),  # exactly 5 % of 100, under 10.00
        ("95.01", "100.00", False),  # 4.99
        ("100.00", "100.00", False),  # no saving
        ("120.00", "100.00", False),  # dearer than the reference
    ],
)
def test_real_saving_edges(amount: str, reference: str, kept: bool) -> None:
    picked = run([cand(amount=amount, reference=reference, trust="1.0")], rules(floor=D(0)))
    assert bool(picked.cards) is kept
    if not kept:
        assert result_of(picked, "x") == "small_saving"


def test_ended_yesterday_is_dropped_and_today_is_kept() -> None:
    assert result_of(run([cand(ends_on=TODAY - timedelta(days=1))]), "x") == "ended"
    assert run([cand(ends_on=TODAY)]).cards


def test_amount_must_be_above_zero_and_in_the_currency() -> None:
    assert result_of(run([cand(amount="0")]), "x") == "no_amount"
    assert result_of(run([cand(currency="USD")]), "x") == "currency"


def test_outside_offer_needs_a_household_category_and_clean_content() -> None:
    other = run([cand(household_category="adult")])
    assert result_of(other, "x") == "category"
    blocked = run([cand(blocked_content=True)])
    assert result_of(blocked, "x") == "blocked_content"
    none = run([cand(household_category=None)])
    assert result_of(none, "x") == "category"


def test_catalog_candidates_skip_the_household_check() -> None:
    sample = cand(live=False, household_category=None, trust="1.0")
    assert run([sample], rules(household_categories=())).cards


def test_duplicates_keep_the_more_trusted_then_the_cheaper() -> None:
    a = cand("a", trust="0.6", product_code="P1")
    b = cand("b", trust="0.8", product_code="P1")
    picked = run([a, b])
    assert [c.id for c in picked.cards] == ["b"] and result_of(picked, "a") == "duplicate"
    c = cand("c", amount="240.00", trust="0.8", product_code="P2")
    d = cand("d", amount="245.00", trust="0.8", product_code="P2")
    assert [x.id for x in run([d, c]).cards] == ["c"]


def test_same_shop_and_title_is_a_duplicate_case_folded() -> None:
    a = cand("a", shop="Shop", title="Phone X")
    b = cand("b", shop="SHOP", title="phone x", trust="0.8")
    picked = run([a, b])
    assert [c.id for c in picked.cards] == ["b"]


def eight() -> list[Candidate]:
    return [
        cand(f"{n}", amount="249.00", category=cat, household_category=cat, trust="1.0")
        for n, cat in zip("12345678", "aabbccdd", strict=True)
    ]


def test_eight_candidates_in_four_categories_give_six_cards_never_three_of_one() -> None:
    picked = run(eight())
    assert len(picked.cards) == 6
    cats = [c.category for c in picked.cards]
    assert all(cats.count(c) <= 2 for c in cats)
    assert [line.result for line in picked.report].count("over_limit") == 2


def test_max_per_category_one_gives_one_per_category() -> None:
    picked = run(eight(), rules(max_per_category=1))
    assert sorted(c.category for c in picked.cards) == ["a", "b", "c", "d"]
    assert [line.result for line in picked.report].count("category_full") == 4


def test_max_cards_zero_gives_no_cards() -> None:
    assert run(eight(), rules(max_cards=0)).cards == ()


def test_equal_scores_order_by_saving_then_title() -> None:
    # both saving parts cap at 1, so the scores tie; the larger saving goes first
    big = cand("big", amount="200.00", reference="300.00", title="Zed", trust="1.0")
    small = cand("small", amount="249.00", reference="299.00", title="Alpha", trust="1.0")
    assert [c.id for c in run([small, big]).cards] == ["big", "small"]
    tie_a = cand("a", title="Alpha", trust="1.0")
    tie_b = cand("b", title="Beta", trust="1.0")
    assert [c.id for c in run([tie_b, tie_a]).cards] == ["a", "b"]


def test_a_live_card_hides_the_sample_cards() -> None:
    live = cand("live")
    sample = cand("s", live=False, trust="1.0", household_category=None)
    picked = run([sample, live])
    assert [c.id for c in picked.cards] == ["live"]
    assert result_of(picked, "s") == "sample_hidden_by_live"


def test_a_live_candidate_that_failed_does_not_hide_the_sample_set() -> None:
    live = cand("live", reference=None)
    sample = cand("s", live=False, trust="1.0", household_category=None)
    assert [c.id for c in run([sample, live]).cards] == ["s"]


def test_report_has_one_line_per_candidate_and_kept_count_matches() -> None:
    cands = [*eight(), cand("gone", reference=None)]
    picked = run(cands)
    assert [line.id for line in picked.report] == [c.id for c in cands]
    assert sum(line.result == "kept" for line in picked.report) == len(picked.cards)


def test_card_json_has_the_spec_fields() -> None:
    target = {"kind": "trend", "id": "x"}
    card = run(
        [cand(amount="59.00", reference="79.00", trust="1.0", featured=False, target=target)]
    ).cards[0]
    data = card.to_json()
    assert data["amount"] == "59.00" and data["amount_label"] == "total_cost"
    assert data["score"] == {
        "total": "0.60", "saving": "1.00", "time": "0.00", "featured": "0.00", "trust": "1.00",
    }
    assert data["sample"] is False and data["target"] == {"kind": "trend", "id": "x"}
    assert data["expires_at"] == "2026-11-23T00:00:00+00:00"


@pytest.mark.parametrize(("days", "time"), [(0, "1.00"), (3, "1.00"), (4, "0.50"), (7, "0.50"), (8, "0.00")])
def test_time_part_edges(days: int, time: str) -> None:
    card = run([cand(ends_on=TODAY + timedelta(days=days))], rules(floor=D(0))).cards[0]
    assert card.score["time"] == time


def test_thresholds_come_from_the_rules() -> None:
    # share 0.20 makes a 20.00 saving on 299.00 (6.7 %) worth 0.33 of the saving part
    r = rules(thresholds=SavingThresholds(share=D("0.20"), amount=D("100")), floor=D(0))
    assert run([cand(amount="279.00")], r).cards[0].score["saving"] == "0.33"


def test_a_saving_under_one_is_dropped_even_at_five_percent() -> None:
    assert result_of(run([cand("a", amount="15.00", reference="15.80")]), "a") == "small_saving"


def test_the_saving_shown_is_rounded_down() -> None:
    card = run([cand("a", amount="100.00", reference="129.999")]).cards[0].to_json()
    assert card["reasons"][0]["amount"] == "29.99"
