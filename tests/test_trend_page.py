"""UX 21 Part A: the trend page. The router, the page's facts, the ended and unknown states.

The trend card is the UX 19 fixture: list price 299.00, offer price 249.00, saving 50.00.
"""

from __future__ import annotations

from html import escape
from typing import Any

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from api_client import ApiClient, TrendEnded
from test_streamlit_app import APP, page_text, run_app
from trend_page import facts_html
from views import route

CARD_ID = "live:a:0123456789"


def live_card(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": CARD_ID,
        "kind": "offer",
        "title": "Noise cancelling headphones",
        "picture": {"icon": "🏷️", "tint": 0, "image": None},
        "amount": "249.00",
        "amount_label": "offer_price",
        "currency": "EUR",
        "shop": "ShopA",
        "found_on": "2026-11-21",
        "ends_on": None,
        "reasons": [{"kind": "saving", "amount": "50.00", "against": "list_price"}],
        "target": {"kind": "trend", "id": CARD_ID},
        "source": {"id": "a", "name": "Deals A", "url": "https://a.test/deal/1", "fetched_at": "2026-11-21T09:30:00+00:00"},
        "sample": False,
        "expires_at": "2026-11-22T09:30:00+00:00",
    }
    return {**base, **changes}


def trend_body(cards: list[dict[str, Any]]) -> dict[str, Any]:
    return {"cards": cards, "source": "live", "built_at": "2026-11-21T09:30:00+00:00", "stale": False}


def open_page(api_url: str, monkeypatch: pytest.MonkeyPatch, card: dict[str, Any] | None) -> AppTest:
    monkeypatch.setattr(ApiClient, "trend", lambda self, trend_id: card)
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["view"] = "trend"
    at.query_params["t"] = CARD_ID
    return at.run()


# --- router ------------------------------------------------------------------


def test_view_trend_with_t_routes_to_trend_without_t_to_home() -> None:
    assert route({"view": "trend", "t": CARD_ID}) == "trend"
    assert route({"view": "trend"}) == "home"
    assert route({"view": "trend", "t": "bad id<"}) == "home"
    assert route({"view": "trend", "t": ""}) == "home"


# --- facts -------------------------------------------------------------------


def test_facts_say_price_label_shop_found_and_saving() -> None:
    html = facts_html(live_card())
    for text in (
        "€249.00", "price, delivery not included", "ShopA", "found 21 Nov, 09:30",
        "€50.00 under the shop&#x27;s list price",
    ):
        assert text in html
    assert "Ends" not in html


def test_total_cost_label_and_end_date_only_when_the_card_has_one() -> None:
    html = facts_html(live_card(amount_label="total_cost", ends_on="2026-11-29"))
    assert "total cost" in html
    assert "price, delivery not included" not in html
    assert "ends Sun 29 Nov" in html


def test_facts_escape_source_text_and_leave_out_a_missing_saving() -> None:
    html = facts_html(live_card(title="<b>Hi</b>", shop="<i>x</i>", reasons=[]))
    assert "<b>Hi" not in html and "&lt;b&gt;Hi" in html
    assert "<i>x" not in html
    assert "under the shop" not in html


@pytest.mark.parametrize("amount", ["0.00", "0.01", "999999.99"])
def test_amount_edges_go_through_the_formatter(amount: str) -> None:
    assert f"€{amount}" in facts_html(live_card(amount=amount))


# --- the page ----------------------------------------------------------------


def test_the_page_shows_facts_links_and_the_ask_bar(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = open_page(api_url, monkeypatch, live_card())
    assert not at.exception
    text = page_text(at)
    for expected in ("Noise cancelling headphones", "price, delivery not included", escape("€50.00 under the shop's list price")):
        assert expected in text
    assert at.query_params["t"] == CARD_ID
    links = {str(b.proto.label): str(b.proto.url) for b in at.get("link_button")}
    assert links == {"See it at ShopA": "https://a.test/deal/1", "Spotted on Deals A": "https://a.test/deal/1"}
    assert at.chat_input[0].placeholder == "Ask about this offer"


def test_a_link_that_is_not_http_is_not_drawn(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    card = live_card(source={"id": "a", "name": "Deals A", "url": "javascript:alert(1)", "fetched_at": None})
    at = open_page(api_url, monkeypatch, card)
    assert not at.exception
    assert not at.get("link_button")
    assert "found 21 Nov" in page_text(at)


def test_an_ended_offer_says_so_and_keeps_back(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def ended(self: ApiClient, trend_id: str) -> None:
        raise TrendEnded

    monkeypatch.setattr(ApiClient, "trend", ended)
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["view"] = "trend"
    at.query_params["t"] = CARD_ID
    at = at.run()
    assert not at.exception
    assert "This offer has ended." in page_text(at)
    assert any(b.key == "nav-back" for b in at.button)


def test_an_unknown_offer_goes_home(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = open_page(api_url, monkeypatch, None)
    assert not at.exception
    assert "What are you shopping for today?" in page_text(at)
    assert "view" not in at.query_params


# --- Home to the page --------------------------------------------------------


def test_a_tap_on_a_trend_card_opens_the_page(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ApiClient, "trends", lambda self: trend_body([live_card()]))
    monkeypatch.setattr(ApiClient, "trend", lambda self, trend_id: live_card())
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    offers = AppTest.from_file(APP, default_timeout=30)
    offers.query_params["view"] = "offers"
    at = next(b for b in offers.run().button if b.key == f"tile-trend-{CARD_ID}").click().run()
    assert at.query_params["view"] == "trend"
    assert at.query_params["t"] == CARD_ID
    assert at.query_params["from"] == "offers"
    assert "price, delivery not included" in page_text(at)


# --- ApiClient.trend ---------------------------------------------------------


@pytest.mark.parametrize(("status", "outcome"), [(200, "card"), (404, None), (422, None), (410, "ended")])
def test_client_trend_maps_200_404_410(monkeypatch: pytest.MonkeyPatch, status: int, outcome: Any) -> None:
    request = httpx.Request("GET", "http://x/trends/id")
    response = httpx.Response(status, json={"card": live_card()} if status == 200 else {"detail": "x"}, request=request)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: response)
    client = ApiClient("http://x")
    if outcome == "ended":
        with pytest.raises(TrendEnded):
            client.trend(CARD_ID)
    elif outcome is None:
        assert client.trend(CARD_ID) is None
    else:
        assert client.trend(CARD_ID) == live_card()


# --- asking about the offer (Part B, through a live test API) ----------------


@pytest.fixture
def live_api(tmp_path: Any) -> Any:
    import asyncio

    from conftest import serve
    from test_trend_about_api import World

    world = World(tmp_path)
    app = world.app
    gen = serve(app)
    url = next(gen)
    asyncio.run(app.state.trends.refresh_once(lambda: world.now, lambda: world.now.date()))
    yield url, httpx.get(f"{url}/trends").json()["cards"][0]
    next(gen, None)  # lets `serve` stop the server


def test_the_ask_bar_opens_a_conversation_that_shows_about_and_the_offer_card(
    live_api: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, card = live_api
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["view"] = "trend"
    at.query_params["t"] = card["id"]
    at = at.run()
    assert not at.exception
    at = at.chat_input[0].set_value("Is it good for flights?").run()
    assert not at.exception
    assert at.query_params["view"] == "chat"
    assert any(b.label == f"About: {card['title']}" for b in at.button)
    text = page_text(at)
    assert "€249.00" in text and "Here is what I know about this offer." in text
    at = next(b for b in at.button if b.key == "about-link").click().run()
    assert at.query_params["view"] == "trend" and at.query_params["t"] == card["id"]


def test_client_trend_quotes_the_id_and_a_body_without_card_is_none(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def fake_get(url: str, **kwargs: Any) -> httpx.Response:
        seen.append(url)
        return httpx.Response(200, json={}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", fake_get)
    assert ApiClient("http://x").trend("../profile") is None
    assert seen == ["http://x/trends/..%2Fprofile"]


def test_link_button_labels_escape_markdown_from_the_feed(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    card = live_card(shop="Shop*A*", source={"id": "a", "name": "Deals_[A]", "url": "https://a.test/d", "fetched_at": None})
    at = open_page(api_url, monkeypatch, card)
    labels = [str(b.proto.label) for b in at.get("link_button")]
    assert labels == ["See it at Shop\\*A\\*", "Spotted on Deals\\_\\[A\\]"]
