"""UX 19 (seams 1, 5, 6): live trend sets, GET /trends/{id} and prices_seen. The feed is a recorded
file served by httpx.MockTransport; no test opens a connection."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from test_api import fake_model, make_settings

from shopperbuddy.api import create_app
from shopperbuddy.config import TrendSettings, TrendSource
from shopperbuddy.fetching import PoliteFetcher
from shopperbuddy.trend_feeds import LiveSource
from shopperbuddy.trend_store import TrendStore

NOW = datetime(2026, 11, 21, 9, 30, tzinfo=UTC)
TODAY = date(2026, 11, 21)
FEEDS = Path(__file__).parent / "fixtures" / "feeds"
LIVE_ID_PREFIX = "live:a:"


class World:
    def __init__(self, tmp_path: Path, feed: str) -> None:
        self.now = NOW
        self.seen: list[httpx.Request] = []
        self.body = (FEEDS / feed).read_bytes()
        base = make_settings(tmp_path)
        trends = replace(
            base.trends, user_agent="TestAgent/1.0", min_interval_s=0,
            household_categories=("electronics",),
            sources=(TrendSource("a", "feed", "https://a.test/feed.xml", "DE", Decimal("0.6"), terms_ok=True),),
        )
        self.settings = replace(base, trends=trends)
        source = LiveSource(trends, lambda: PoliteFetcher(trends, httpx.MockTransport(self.handle), lambda: 0.0, lambda s: None), "EUR")
        app = create_app(
            self.settings, fake_model(), "demo", now_fn=lambda: self.now, today_fn=lambda: self.now.date(),
            trend_sources=[source],
        )
        self.client = TestClient(app)
        self.app = app

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if request.url.path == "/feed.xml":
            return httpx.Response(200, content=self.body)
        return httpx.Response(404)

    def refresh(self) -> None:
        asyncio.run(self.app.state.trends.refresh_once(lambda: self.now, lambda: self.now.date()))


def test_a_refresh_makes_a_live_set_of_live_cards_only(tmp_path: Path) -> None:
    world = World(tmp_path, "deals_a.xml")
    with world.client as client:
        world.refresh()
        body = client.get("/trends").json()
    assert body["source"] == "live"
    assert [c["id"].startswith(LIVE_ID_PREFIX) for c in body["cards"]] == [True]
    assert all(c["sample"] is False for c in body["cards"])


def test_a_feed_whose_items_all_fail_the_gate_keeps_the_sample_set(tmp_path: Path) -> None:
    world = World(tmp_path, "deals_failing.xml")
    with world.client as client:
        world.refresh()
        body = client.get("/trends").json()
    assert body["source"] == "sample"
    assert body["cards"][0]["id"] == "sample:sennheiser-momentum-4"


def test_one_card_by_id_unknown_id_and_expired_id(tmp_path: Path) -> None:
    world = World(tmp_path, "deals_a.xml")
    with world.client as client:
        world.refresh()
        card_id = client.get("/trends").json()["cards"][0]["id"]
        found = client.get(f"/trends/{card_id}")
        assert found.status_code == 200 and found.json()["card"]["id"] == card_id
        assert client.get("/trends/live:a:nope").status_code == 404
        world.now = NOW + timedelta(hours=24, seconds=-1)
        assert client.get(f"/trends/{card_id}").status_code == 200
        world.now = NOW + timedelta(hours=24)
        assert client.get(f"/trends/{card_id}").status_code == 410


def test_prices_seen_has_one_row_per_item_per_day(tmp_path: Path) -> None:
    world = World(tmp_path, "deals_a.xml")
    store = TrendStore(world.settings.app_path)
    with world.client:
        world.refresh()
        assert store.prices_seen_count(TODAY) == 5
        world.refresh()
        assert store.prices_seen_count(TODAY) == 5
        world.now = NOW + timedelta(days=1)
        world.refresh()
    assert store.prices_seen_count(TODAY + timedelta(days=1)) == 5


def test_prices_seen_is_kept_90_days(tmp_path: Path) -> None:
    store = TrendStore(tmp_path / "app.sqlite")
    store.record_prices(TODAY, [("x", "a", Decimal("1.00"), "EUR")])
    store.record_prices(TODAY + timedelta(days=90), [("y", "a", Decimal("1.00"), "EUR")])
    assert store.prices_seen_count(TODAY) == 1
    store.record_prices(TODAY + timedelta(days=91), [("z", "a", Decimal("1.00"), "EUR")])
    assert store.prices_seen_count(TODAY) == 0 and store.prices_seen_count(TODAY + timedelta(days=90)) == 1


def test_a_page_load_sends_no_request(tmp_path: Path) -> None:
    world = World(tmp_path, "deals_a.xml")
    with world.client as client:
        client.get("/trends")
        client.get("/trends/sample:sony-wh1000xm5")
    assert world.seen == []


def test_the_refresh_report_names_the_source_line(tmp_path: Path) -> None:
    world = World(tmp_path, "deals_a.xml")
    with world.client:
        result = asyncio.run(world.app.state.trends.refresh_once(lambda: NOW, lambda: TODAY))
    assert any(line["id"] == "source:a" and line["result"].startswith("fetched: sent 1") for line in result.report)


def test_no_live_source_leaves_the_sample_set_unchanged(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path), fake_model(), "demo", now_fn=lambda: NOW, today_fn=lambda: TODAY)
    with TestClient(app) as client:
        assert client.get("/trends").json()["source"] == "sample"
        assert client.get("/trends/sample:sony-wh1000xm5").status_code == 200


def test_default_settings_have_no_live_source() -> None:
    assert TrendSettings().sources == ()
