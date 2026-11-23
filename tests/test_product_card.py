"""The product card: pure functions, no server (seam 4)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from product_card import ProductCardView, from_compare_item, product_card_html


def view(**changes: Any) -> ProductCardView:
    base = ProductCardView(
        picture={"icon": "🎧", "tint": 2},
        badge=None,
        title="Sennheiser Momentum 4",
        chips=["Long battery"],
        warn_chips=[],
        note=None,
        amount="238.99",
        amount_label="total_cost",
        currency="EUR",
        shop="AudioHub",
        found_on="2026-11-20",
        sample=True,
    )
    return replace(base, **changes)


def item(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "product": {"id": "p", "name": "Sennheiser Momentum 4", "category": "c", "icon": "🎧", "tint": 1},
        "chips": ["Good noise cancelling", "Over budget"],
        "total_cost": "238.99",
        "shop": "AudioHub",
        "best_fit": False,
        "over_budget": False,
        "reason": "Best battery life in this list",
        "deal": {"best": {"found_on": "2026-11-20"}, "sample": True},
    }
    return {**base, **changes}


def test_total_cost_card_shows_amount_label_shop_day_and_sample_mark() -> None:
    html = product_card_html(view())
    for text in ("€238.99", "total incl. delivery", "AudioHub", "20 Nov", "sample data"):
        assert text in html


def test_offer_price_label_and_no_sample_mark_when_not_sample() -> None:
    html = product_card_html(view(amount_label="offer_price", sample=False))
    assert "price, delivery not included" in html
    assert "total incl. delivery" not in html
    assert "sample data" not in html


def test_three_chips_and_one_warn_chip_give_two_chips_warn_first() -> None:
    html = product_card_html(view(chips=["A1", "B2", "C3"], warn_chips=["Over budget"]))
    assert html.count('class="sb-chip') == 2
    assert html.index("Over budget") < html.index("A1")
    assert "B2" not in html and "C3" not in html
    assert 'sb-chip sb-chip--warn">Over budget' in html


def test_two_warn_chips_and_zero_chips_edges() -> None:
    assert product_card_html(view(chips=[], warn_chips=[])).count('class="sb-chip') == 0
    html = product_card_html(view(chips=["A1"], warn_chips=["W1", "W2", "W3"]))
    assert html.count('class="sb-chip') == 2 and "A1" not in html and "W3" not in html


def test_note_shown_when_given_and_absent_when_none() -> None:
    assert "Best battery life" in product_card_html(view(note="Best battery life"))
    assert "sb-note" not in product_card_html(view(note=None))


def test_badge_shown_only_when_given() -> None:
    assert product_card_html(view(badge="Best fit")).count("Best fit") == 1
    assert "sb-best" not in product_card_html(view())


@pytest.mark.parametrize("badge", [None, "Best fit"])
@pytest.mark.parametrize("note", [None, "Best battery life in this list"])
@pytest.mark.parametrize("sample", [True, False])
@pytest.mark.parametrize("label", ["total_cost", "offer_price"])
def test_card_never_draws_stars_strikethrough_percent_or_countdown(
    badge: str | None, note: str | None, sample: bool, label: str
) -> None:
    html = product_card_html(view(badge=badge, note=note, sample=sample, amount_label=label))
    for banned in ("★", "<s>", "<del>", "line-through", "%"):
        assert banned not in html


def test_every_string_is_escaped() -> None:
    html = product_card_html(
        view(
            title="<b>x</b>",
            chips=["<u>c</u>"],
            warn_chips=["<i>w</i>"],
            note="<em>n</em>",
            shop="<s>shop</s>",
            amount="<1>",
            badge="<b>B</b>",
            picture={"icon": "<i>", "tint": 1},
        )
    )
    for raw in ("<b>", "<u>", "<i>", "<em>", "<s>"):
        assert raw not in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html


def test_image_picture_is_drawn_as_the_tinted_tile() -> None:
    html = product_card_html(view(picture={"image": "https://example.com/a.png"}))
    assert "sb-thumb" in html and "example.com" not in html and "<img" not in html


def test_unknown_currency_and_zero_amount_edges() -> None:
    assert "€0.00" in product_card_html(view(amount="0.00"))
    assert "CHF 0.01" in product_card_html(view(amount="0.01", currency="CHF"))


def test_from_compare_item_takes_found_on_and_shop() -> None:
    v = from_compare_item(item(shop="TechMarkt", deal={"best": {"found_on": "2026-11-01"}}), "EUR")
    assert v.found_on == "2026-11-01" and v.shop == "TechMarkt"
    assert v.amount == "238.99" and v.amount_label == "total_cost" and v.currency == "EUR"
    assert v.title == "Sennheiser Momentum 4" and v.picture == {"icon": "🎧", "tint": 1}


def test_from_compare_item_note_is_reason_unless_over_budget() -> None:
    assert from_compare_item(item(), "EUR").note == "Best battery life in this list"
    over = from_compare_item(item(over_budget=True, reason="Over your budget"), "EUR")
    assert over.note is None and over.warn_chips == ["Over budget"]
    assert "Over budget" not in over.chips


def test_from_compare_item_badge_and_sample() -> None:
    assert from_compare_item(item(best_fit=True), "EUR").badge == "Best fit"
    assert from_compare_item(item(), "EUR").badge is None
    assert from_compare_item(item(deal={"best": {"found_on": "2026-11-20"}, "sample": False}), "EUR").sample is False
