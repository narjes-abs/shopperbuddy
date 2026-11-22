"""Card rendering helpers of the Streamlit client: pure functions, no server."""

from __future__ import annotations

from typing import Any

from cards_view import compare_tile_html, deal_card_html, money, next_best_html, weekday


def deal(name: str = "Sony WH-1000XM5", shop: str = "AudioHub") -> dict[str, Any]:
    return {
        "type": "deal",
        "product": {"id": "p", "name": name, "category": "headphones", "icon": "🎧", "tint": 1},
        "best": {
            "shop": shop,
            "url": "https://example.com/x",
            "total_cost": "268.99",
            "arrives_on": "2026-11-27",
            "found_on": "2026-11-20",
        },
        "breakdown": [],
        "unconfirmed_stacking": False,
        "chips": ["Cheapest of 3 shops"],
        "shops_checked": 3,
        "runner_up": {
            "shop": "TechMarkt",
            "url": "https://example.com/y",
            "total_cost": "289.99",
            "arrives_on": "2026-11-26",
            "found_on": "2026-11-20",
        },
        "others": [],
        "currency": "EUR",
        "sample": True,
    }


def test_money_formats_euro_with_symbol() -> None:
    assert money("268.99", "EUR") == "€268.99"


def test_weekday_from_iso_date() -> None:
    assert weekday("2026-11-27") == "Fri"


def test_deal_card_html_shows_total_shop_and_dates() -> None:
    html = deal_card_html(deal())
    assert "€268.99" in html
    assert "Total cost · Sony WH-1000XM5" in html
    assert "AudioHub · arrives Fri · price from 20 Nov" in html
    assert "Cheapest of 3 shops" in html


def test_deal_card_html_escapes_catalog_strings() -> None:
    card = deal(name="<b>x</b>", shop="<i>s</i>")
    card["chips"] = ["<u>c</u>"]
    html = deal_card_html(card)
    assert "<b>x</b>" not in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html
    assert "<i>s</i>" not in html
    assert "<u>c</u>" not in html


def test_unconfirmed_stacking_adds_warn_chip() -> None:
    card = deal()
    card["unconfirmed_stacking"] = True
    assert "Stacking not confirmed" in deal_card_html(card)
    assert "Stacking not confirmed" not in deal_card_html(deal())


def test_next_best_line_and_none_without_runner_up() -> None:
    assert "Next best: TechMarkt €289.99, arrives Thu." in next_best_html(deal())
    card = deal()
    card["runner_up"] = None
    assert next_best_html(card) == ""


def test_compare_tile_html_escapes_and_marks_best_fit() -> None:
    item = {
        "product": {"id": "p", "name": "<b>x</b>", "category": "c", "icon": "🎧", "tint": 2},
        "chips": ["<u>c</u>"],
        "total_cost": "229.00",
        "shop": "AudioHub",
        "best_fit": True,
        "over_budget": True,
        "reason": "r",
        "deal": deal(),
    }
    html = compare_tile_html(item, "EUR")
    assert "&lt;b&gt;x&lt;/b&gt;" in html and "<b>x</b>" not in html
    assert "<u>c</u>" not in html
    assert "sb-thumb--2" in html and "sb-tile--best" in html and "Best fit" in html
    assert "Over budget" in html and "€229.00" in html


def test_over_budget_chip_shows_once_as_warning() -> None:
    item = {
        "product": {"id": "p", "name": "AirPods Max", "category": "c", "icon": "🎧", "tint": 3},
        "chips": ["Good noise cancelling", "Over budget"],
        "total_cost": "549.00",
        "shop": "AudioHub",
        "best_fit": False,
        "over_budget": True,
        "reason": "Over your budget",
        "deal": deal(),
    }
    html = compare_tile_html(item, "EUR")
    assert html.count("Over budget") == 1
    assert "sb-chip--warn" in html


def test_deal_card_meta_ends_with_sample_data_only_for_sample_cards() -> None:
    assert "· sample data" in deal_card_html(deal())
    assert "sample data" not in deal_card_html({**deal(), "sample": False})
