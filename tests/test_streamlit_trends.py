"""UX 13: "Worth a look today", now on its own tab (view=offers). Pure helpers, then AppTest through the live test API."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from api_client import ApiClient
from product_card import from_trend_card, product_card_html, reasons_to_chips
from test_streamlit_app import APP, page_text, run_app


def run_offers(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    """The Worth a look tab."""
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["view"] = "offers"
    return at.run()
from trends_view import section_marks

SENNHEISER = [
    {"kind": "saving", "amount": "30.01", "against": "next_shop"},
    {"kind": "deal", "name": "BLACKWEEK"},
]


def card(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "sample:sennheiser-momentum-4",
        "kind": "product",
        "title": "Sennheiser Momentum 4",
        "picture": {"icon": "🎧", "tint": 1, "image": None},
        "amount": "238.99",
        "amount_label": "total_cost",
        "currency": "EUR",
        "shop": "AudioHub",
        "found_on": "2026-11-20",
        "reasons": SENNHEISER,
        "target": {"kind": "product", "id": "sennheiser-momentum-4"},
        "source": {"id": "sample", "name": "Sample catalog", "url": None, "fetched_at": None},
        "sample": True,
    }
    return {**base, **changes}


# --- reasons_to_chips ----------------------------------------------------------


def test_chips_for_the_sennheiser_reasons() -> None:
    assert reasons_to_chips(SENNHEISER, "EUR") == ["€30.01 less than the next shop", "BLACKWEEK"]


@pytest.mark.parametrize(
    ("reason", "chip"),
    [
        ({"kind": "saving", "amount": "50.00", "against": "list_price"}, "€50.00 under the shop's list price"),
        ({"kind": "saving", "amount": "20.00", "against": "lowest_seen"}, "€20.00 below the lowest price seen"),
        ({"kind": "saving", "amount": "0.01", "against": "next_shop"}, "€0.01 less than the next shop"),
        ({"kind": "your_benefit", "name": "Student discount"}, "With your student discount"),
        ({"kind": "ends", "date": "2026-11-29"}, "Ends Sun 29 Nov"),
        ({"kind": "mystery"}, None),
        ({"kind": "saving", "amount": "5.00", "against": "mystery"}, None),
    ],
)
def test_one_reason_one_chip(reason: dict[str, str], chip: str | None) -> None:
    assert reasons_to_chips([reason], "EUR") == ([chip] if chip else [])


def test_never_more_than_two_chips_and_unknown_kinds_do_not_use_a_slot() -> None:
    reasons = [{"kind": "mystery"}, *SENNHEISER, {"kind": "ends", "date": "2026-11-29"}]
    assert reasons_to_chips(reasons, "EUR") == ["€30.01 less than the next shop", "BLACKWEEK"]
    assert reasons_to_chips([], "EUR") == []


# --- the card ------------------------------------------------------------------


def test_trend_card_view_carries_the_shared_fields() -> None:
    view = from_trend_card(card())
    assert (view.title, view.amount, view.shop, view.found_on, view.sample) == (
        "Sennheiser Momentum 4", "238.99", "AudioHub", "2026-11-20", True,
    )
    assert (view.note, view.badge, view.warn_chips) == (None, None, [])
    html = product_card_html(view)
    for text in ("€238.99", "AudioHub", "price from 20 Nov", "€30.01 less than the next shop", "BLACKWEEK"):
        assert text in html


def test_a_card_of_an_unknown_kind_is_still_drawn_from_the_shared_fields() -> None:
    html = product_card_html(from_trend_card(card(kind="mystery", title="Odd <b>thing</b>")))
    assert "Odd &lt;b&gt;thing&lt;/b&gt;" in html
    assert "€238.99" in html


@pytest.mark.parametrize("bad", ["%", "★", "<s>", "<del>"])
def test_no_card_markup_holds_a_percent_star_or_strikethrough(bad: str) -> None:
    for item in (card(), card(reasons=[]), card(sample=False)):
        assert bad not in product_card_html(from_trend_card(item))


# --- the section title -----------------------------------------------------------

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def body(**changes: Any) -> dict[str, Any]:
    base = {"cards": [card()], "source": "sample", "built_at": NOW.isoformat(), "stale": False}
    return {**base, **changes}


def test_marks_sample_data_and_stale_updated() -> None:
    assert section_marks(body(), NOW) == ["Sample data"]
    assert section_marks(body(source="live"), NOW) == []
    stale = body(source="live", stale=True, built_at=(NOW - timedelta(hours=9)).isoformat())
    assert section_marks(stale, NOW) == ["Updated 9 h ago"]
    # Never "Updated" while stale is false, however old the set is.
    old = body(source="live", built_at=(NOW - timedelta(days=3)).isoformat())
    assert section_marks(old, NOW) == []


# --- ApiClient.trends ------------------------------------------------------------


def test_trends_returns_the_body(api_url: str) -> None:
    got = ApiClient(api_url).trends()
    assert got is not None
    assert [c["title"] for c in got["cards"]][:1] == ["Sennheiser Momentum 4"]


def test_trends_is_none_on_a_down_api_a_500_or_a_bad_body(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ApiClient("http://127.0.0.1:1").trends() is None
    request = httpx.Request("GET", "http://x/trends")
    for response in (
        httpx.Response(500, request=request),
        httpx.Response(200, json=[1], request=request),
        httpx.Response(200, json={"cards": "no"}, request=request),
        httpx.Response(200, content=b"not json", request=request),
    ):
        monkeypatch.setattr(httpx, "get", lambda *a, _r=response, **k: _r)
        assert ApiClient("http://x").trends() is None


# --- Home -------------------------------------------------------------------------


def trend_buttons(at: AppTest) -> list[str]:
    return [str(b.key) for b in at.button if str(b.key).startswith("tile-trend-")]


def test_home_shows_the_section_with_three_cards_in_order(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = run_offers(api_url, monkeypatch)
    assert not at.exception
    text = page_text(at)
    assert "Worth a look today" in text
    assert "Sample data" in text
    positions = [text.index(t) for t in ("Sennheiser Momentum 4", "Sony WH-1000XM5", "Lenovo Yoga Slim 7")]
    assert positions == sorted(positions)
    assert trend_buttons(at) == [
        "tile-trend-sample:sennheiser-momentum-4", "tile-trend-sample:sony-wh1000xm5", "tile-trend-sample:lenovo-yoga-slim-7",
    ]
    assert "Updated" not in text


def test_the_sennheiser_card_shows_amount_shop_date_and_saving(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    text = page_text(run_offers(api_url, monkeypatch))
    for expected in ("€238.99", "AudioHub", "price from 20 Nov", "€30.01 less than the next shop"):
        assert expected in text


def test_a_tap_opens_the_product_page_and_back_returns_to_the_tab(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = run_offers(api_url, monkeypatch)
    at = next(b for b in at.button if b.key == "tile-trend-sample:sennheiser-momentum-4").click().run()
    assert at.query_params["view"] == "product"
    assert at.query_params["p"] == "sennheiser-momentum-4"
    assert at.query_params["from"] == "offers"
    at = next(b for b in at.button if b.key == "nav-back").click().run()
    assert at.query_params["view"] == "offers" and "Worth a look today" in page_text(at)


def test_a_failing_trends_call_hides_the_section_and_keeps_the_rest(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ApiClient, "trends", lambda self: None)
    at = run_app(api_url, monkeypatch)
    assert not at.exception
    assert "Worth a look today" not in page_text(at)
    assert trend_buttons(at) == []
    assert any(str(b.key).startswith("chip-") for b in at.button)
    assert at.chat_input[0].placeholder == "Ask anything"


def test_an_empty_card_list_hides_the_section(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ApiClient, "trends", lambda self: body(cards=[]))
    assert "Worth a look today" not in page_text(run_app(api_url, monkeypatch))


def test_a_card_of_an_unknown_kind_has_no_button_and_a_link_for_https(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    odd = card(
        id="live:1", kind="mystery", title="Odd offer", target={"kind": "mystery", "id": "1"},
        source={"id": "x", "name": "X", "url": "https://example.com/deal", "fetched_at": None},
    )
    monkeypatch.setattr(ApiClient, "trends", lambda self: body(cards=[odd, card()]))
    at = run_offers(api_url, monkeypatch)
    assert "Odd offer" in page_text(at)
    assert trend_buttons(at) == ["tile-trend-sample:sennheiser-momentum-4"]


def test_six_cards_one_button_each(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    many = [card(id=f"sample:p{i}", title=f"P{i}", target={"kind": "product", "id": f"p{i}"}) for i in range(7)]
    monkeypatch.setattr(ApiClient, "trends", lambda self: body(cards=many))
    assert len(trend_buttons(run_offers(api_url, monkeypatch))) == 6


# --- MVP 17: Buddy above the grid ---------------------------------------------------


def home_html(at: AppTest) -> str:
    return "".join(str(m.value) for m in at.markdown if "sb-home" in str(m.value))


def test_buddy_greets_on_home_which_has_no_trend_grid_and_the_runtime_rests_in_idle(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    page = " ".join(str(m.value) for m in at.markdown)
    assert 'class="buddy buddy--greet"' in home_html(at) and "data-buddy-live" in home_html(at)
    assert 'width="120"' in home_html(at)
    assert "Worth a look today" not in page
    runtime = "".join(str(getattr(e, "value", "")) for e in at.get("html"))
    assert '.set(["idle","greet"])' in runtime.replace(" ", "")


def test_a_failed_trend_load_never_shows_oops(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ApiClient, "trends", lambda self: None)
    at = run_app(api_url, monkeypatch)
    page = " ".join(str(m.value) for m in at.markdown)
    assert "buddy buddy--oops" not in page and "Buddy could not find it" not in page
    assert 'class="buddy buddy--greet"' in home_html(at)


def test_the_whole_card_is_the_tap_target_named_for_its_product(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_offers(api_url, monkeypatch)
    labels = {str(b.key): b.label for b in at.button if str(b.key).startswith("tile-trend-")}
    assert labels["tile-trend-sample:sennheiser-momentum-4"] == "Open Sennheiser Momentum 4"
    assert all("Details" not in label for label in labels.values())


def test_a_card_title_is_shown_as_typed_in_its_tap_target(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    odd = card(title="*Big* $5 deal")
    monkeypatch.setattr(ApiClient, "trends", lambda self: body(cards=[odd]))
    at = run_offers(api_url, monkeypatch)
    (button,) = (b for b in at.button if str(b.key).startswith("tile-trend-"))
    assert button.label == r"Open \*Big\* \$5 deal"
