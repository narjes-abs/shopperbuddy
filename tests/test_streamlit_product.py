"""UX 10: the product page. Pure helpers, then AppTest through the live test API."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from product_page import benefit_mark, offers_html
from test_streamlit_app import APP, ask_sony, button_labels, click, run_app
from views import route

SONY = "sony-wh1000xm5"


def page_text(at: AppTest) -> str:
    """The page's text without the style block (its CSS holds a percent sign)."""
    return " ".join(str(m.value) for m in at.markdown if not str(m.value).startswith("<style>"))


def open_product(api_url: str, monkeypatch: pytest.MonkeyPatch, product: str, **params: str) -> AppTest:
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["view"] = "product"
    at.query_params["p"] = product
    for key, value in params.items():
        at.query_params[key] = value
    return at.run()


def offer(shop: str = "AudioHub", **changes: Any) -> dict[str, Any]:
    base = {
        "shop": shop,
        "url": "https://example.com/x",
        "price": "279.00",
        "shipping": "4.99",
        "total_cost": "268.99",
        "arrives_on": "2026-11-27",
        "found_on": "2026-11-20",
        "is_best": False,
    }
    return {**base, **changes}


# --- route -------------------------------------------------------------------


def test_route_product_needs_a_valid_id() -> None:
    assert route({"view": "product", "p": SONY}) == "product"
    assert route({"view": "product", "p": "a.b"}) == "home"
    assert route({"view": "product"}) == "home"
    assert route({"view": "product", "p": "x" * 65}) == "home"
    assert route({"view": "product", "p": "x" * 64}) == "product"
    assert route({"view": "product", "p": "A"}) == "home"


# --- pure helpers ------------------------------------------------------------


def test_shop_rows_escape_names_and_show_each_found_date() -> None:
    html = offers_html(
        [offer("<b>Evil</b>", is_best=True), offer("TechMarkt", found_on="2026-11-21")], "EUR"
    )
    assert "<b>Evil</b>" not in html and "&lt;b&gt;Evil&lt;/b&gt;" in html
    assert "price from 20 Nov" in html and "price from 21 Nov" in html


def test_only_the_best_row_carries_the_best_mark() -> None:
    html = offers_html([offer(is_best=True), offer("TechMarkt")], "EUR")
    assert html.count("Best") == 1
    assert html.index("Best") < html.index("TechMarkt")


def test_shop_row_shows_total_price_and_delivery_and_free_delivery_edge() -> None:
    html = offers_html([offer(), offer("Free", shipping="0.00")], "EUR")
    assert "€268.99" in html and "€279.00" in html and "delivery €4.99" in html
    assert "free delivery" in html and "delivery €0.00" not in html


def test_no_offers_gives_no_markup() -> None:
    assert offers_html([], "EUR") == ""


def test_benefit_mark_for_the_four_field_combinations() -> None:
    def mark(held: bool | None, applied: bool) -> str:
        return benefit_mark({"shop": "AudioHub", "held": held, "applied": applied})

    assert mark(True, True) == "applied"
    assert mark(False, True) == "applied"  # applied wins
    assert mark(True, False) == "you hold this"
    assert mark(False, False) == "not yours yet"
    assert mark(None, False) == "open to anyone at AudioHub"


# --- the page ----------------------------------------------------------------


def test_sony_page_shows_total_shop_date_and_sample_mark(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_product(api_url, monkeypatch, SONY)
    assert not at.exception
    text = page_text(at)
    for expected in ("Sony WH-1000XM5", "€268.99", "AudioHub", "price from 20 Nov", "sample data"):
        assert expected in text


def test_how_the_total_is_made_lists_the_lines_ending_in_the_total(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_product(api_url, monkeypatch, SONY)
    text = page_text(at)
    assert "How the total is made" in text
    table = next(str(m.value) for m in at.markdown if 'class="sb-breakdown"' in str(m.value))
    assert table.index("€279.00") < table.index("-€15.00") < table.index("€4.99") < table.index("€268.99")
    assert "BLACKWEEK" in table and table.endswith("</table>")


def test_all_shops_in_order_with_best_on_the_first_only(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_product(api_url, monkeypatch, SONY)
    rows = [str(m.value) for m in at.markdown if 'class="sb-offer' in str(m.value)]
    html = "".join(rows)
    positions = [html.index(x) for x in ("AudioHub", "TechMarkt", "SoundShop", "CityElectro")]
    assert positions == sorted(positions)
    for total in ("€268.99", "€289.99", "€299.00", "€309.00"):
        assert total in html
    assert html.count("Best") == 1 and html.index("Best") < html.index("TechMarkt")


def test_discounts_and_deals_show_applied_and_not_yours_yet(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_product(api_url, monkeypatch, SONY)
    text = page_text(at)
    assert "Discounts and deals" in text
    assert "BLACKWEEK" in text and "applied" in text
    assert "Student discount" in text and "not yours yet" in text
    assert "Add in Settings" in button_labels(at)


def test_holding_the_student_discount_changes_the_best_shop(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    httpx.put(f"{api_url}/profile", json={"held_benefit_ids": ["soundshop-student"]}).raise_for_status()
    at = open_product(api_url, monkeypatch, SONY)
    text = page_text(at)
    assert "€259.00" in text and "SoundShop" in text
    rows = "".join(str(m.value) for m in at.markdown if 'class="sb-offer' in str(m.value))
    assert rows.index("SoundShop") < rows.index("AudioHub")
    assert rows.index("€259.00") < rows.index("€268.99")
    assert "not yours yet" not in text and "Add in Settings" not in button_labels(at)


def test_deal_card_link_opens_the_product_page_and_back_returns_to_the_chat(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(ask_sony(run_app(api_url, monkeypatch)), "No discounts")
    conversation = at.query_params["c"]
    at = click(at, "How is this calculated? ›")
    assert not at.exception
    assert at.query_params["view"] == "product" and at.query_params["p"] == SONY
    assert at.query_params["from"] == "chat" and at.query_params["c"] == conversation
    assert "How the total is made" in page_text(at)
    at = next(b for b in at.button if b.key == "nav-back").click().run()
    assert at.query_params["view"] == "chat" and at.query_params["c"] == conversation
    assert "Best price for Sony WH-1000XM5" in page_text(at)
    assert "How the total is made" not in page_text(at)


def test_a_tap_on_the_first_compare_tile_opens_that_product(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at.chat_input[0].set_value("Headphones for flights under €300").run()
    at = click(at, "Open Sennheiser Momentum 4")
    assert not at.exception
    assert at.query_params["p"] == "sennheiser-momentum-4" and at.query_params["from"] == "chat"
    assert "Sennheiser Momentum 4" in page_text(at)


def test_unknown_product_says_not_in_the_catalog_with_a_back_button(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_product(api_url, monkeypatch, "no-such-product")
    assert not at.exception
    assert "Not in the catalog" in page_text(at)
    assert "nav-back" in [b.key for b in at.button]


def test_back_without_from_or_from_home_goes_home_and_history_goes_to_history(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for came, expected in ((None, None), ("home", None), ("nonsense", None), ("history", "history")):
        extra = {"from": came} if came else {}
        at = open_product(api_url, monkeypatch, SONY, **extra)
        at = next(b for b in at.button if b.key == "nav-back").click().run()
        assert at.query_params.get("view") == expected
        assert "p" not in at.query_params


def test_the_page_draws_no_stars_percents_or_crossed_out_prices(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for product in (SONY, "no-such-product"):
        text = page_text(open_product(api_url, monkeypatch, product))
        for banned in ("★", "%", "<s>", "<del>", "line-through"):
            assert banned not in text


# --- MVP 18: the Ask Buddy button --------------------------------------------


def test_ask_buddy_button_opens_an_empty_chat_about_the_product(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = open_product(api_url, monkeypatch, SONY)
    button = next(b for b in at.button if b.key == "ask-buddy")
    assert button.label == "Ask Buddy"
    at = button.click().run()
    assert not at.exception
    assert at.query_params["view"] == "chat" and len(at.query_params["c"]) == 32
    assert "About: Sony WH-1000XM5" in button_labels(at)
    assert len(at.chat_message) == 0  # nothing is said until the shopper asks


def test_ask_buddy_icon_rests_idle_and_listens_on_hover_and_focus(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from mascot import MascotState, data_uri

    at = open_product(api_url, monkeypatch, SONY)
    css = next(str(m.value) for m in at.markdown if str(m.value).startswith("<style>.st-key-ask-buddy"))
    idle, listening = data_uri(MascotState.IDLE), data_uri(MascotState.LISTENING)
    assert css.count(idle) == 1 and css.count(listening) == 1
    assert css.index(idle) < css.index(":hover") < css.index(listening)
    assert ":focus-visible" in css
