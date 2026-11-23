"""UX 16 (seam 5): the trend store, the served set, the refresh run, the command."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from test_api import fake_model, make_settings
from test_config import TOML, write_config

from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.config import load_settings
from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.profile import ProfileStore
from shopperbuddy.trend_store import TrendService, TrendStore, main

NOW = datetime(2026, 11, 21, 9, 30, tzinfo=UTC)
TODAY = date(2026, 11, 21)


def service(tmp_path: Path, refresh_hours: int = 8, **sources: Any) -> TrendService:
    base = make_settings(tmp_path)
    settings = replace(base, trends=replace(base.trends, refresh_hours=refresh_hours))
    return TrendService(settings, load_catalog(), ProfileStore(settings.app_path), SavingThresholds(), **sources)


def card(i: int, expires: datetime, category: str | None = None) -> dict[str, Any]:
    return {"id": f"live:{i}", "category": category or f"cat{i}", "expires_at": expires.isoformat()}


def put(svc: TrendService, built: datetime, cards: list[dict[str, Any]], source: str = "live") -> None:
    svc.store.save(built, source, "x", cards, [])


def test_first_served_set_is_stored_once_and_reused(tmp_path: Path) -> None:
    svc = service(tmp_path)
    first = svc.served(NOW, TODAY)
    second = svc.served(NOW + timedelta(minutes=5), TODAY)
    assert svc.store.count() == 1
    assert second["built_at"] == first["built_at"] == NOW.isoformat()


def test_holding_a_benefit_builds_a_new_sample_set(tmp_path: Path) -> None:
    svc = service(tmp_path)
    svc.served(NOW, TODAY)
    store = ProfileStore(svc.settings.app_path)
    store.save(replace(store.load(), held_benefit_ids=("soundshop-student",), benefits_answered=True))
    later = NOW + timedelta(minutes=1)
    body = svc.served(later, TODAY)
    assert body["built_at"] == later.isoformat()
    assert "sample:bose-qc-ultra" in [c["id"] for c in body["cards"]]


def test_next_day_builds_a_new_sample_set(tmp_path: Path) -> None:
    svc = service(tmp_path)
    svc.served(NOW, TODAY)
    next_day = NOW + timedelta(hours=1)
    body = svc.served(next_day, TODAY + timedelta(days=1))
    assert body["built_at"] == next_day.isoformat() and svc.store.count() == 2


@pytest.mark.parametrize(("hours", "stale"), [(9, True), (7, False), (8, False)])
def test_live_set_is_stale_only_when_older_than_refresh_hours(tmp_path: Path, hours: int, stale: bool) -> None:
    svc = service(tmp_path)
    put(svc, NOW - timedelta(hours=hours), [card(1, NOW + timedelta(days=1))])
    body = svc.served(NOW, TODAY)
    assert (body["stale"], body["source"]) == (stale, "live")


def test_old_sample_set_is_rebuilt_and_never_stale(tmp_path: Path) -> None:
    svc = service(tmp_path)
    svc.store.save(NOW - timedelta(hours=9), "sample", svc.profile_key(TODAY), [], [])
    body = svc.served(NOW, TODAY)
    assert (body["stale"], body["source"], body["built_at"]) == (False, "sample", NOW.isoformat())


@pytest.mark.parametrize(("delta", "served"), [(timedelta(seconds=-1), False), (timedelta(0), False), (timedelta(seconds=1), True)])
def test_card_past_expires_at_is_never_served(tmp_path: Path, delta: timedelta, served: bool) -> None:
    svc = service(tmp_path)  # refresh is off by default
    put(svc, NOW - timedelta(hours=1), [card(1, NOW + delta)])
    assert bool(svc.served(NOW, TODAY)["cards"]) is served


def test_two_expired_cards_are_skipped_and_six_are_served(tmp_path: Path) -> None:
    svc = service(tmp_path)
    cards = [card(i, NOW - timedelta(seconds=1) if i < 2 else NOW + timedelta(hours=1)) for i in range(24)]
    put(svc, NOW - timedelta(hours=1), cards)
    ids = [c["id"] for c in svc.served(NOW, TODAY)["cards"]]
    assert ids == [f"live:{i}" for i in range(2, 8)]


def test_per_category_limit_applies_in_stored_order(tmp_path: Path) -> None:
    svc = service(tmp_path)
    put(svc, NOW, [card(i, NOW + timedelta(hours=1), "same") for i in range(4)])
    assert [c["id"] for c in svc.served(NOW, TODAY)["cards"]] == ["live:0", "live:1"]


def test_six_refresh_runs_leave_five_rows(tmp_path: Path) -> None:
    svc = service(tmp_path)
    for i in range(6):
        moment = NOW + timedelta(minutes=i)
        result = asyncio.run(svc.refresh_once(lambda: moment, lambda: TODAY))
        assert result.status == "ok"
    assert svc.store.count() == 5


class Boom:
    name = "boom"

    async def candidates(self, now: datetime, today: date) -> list[Any]:
        raise RuntimeError("down")


class Slow:
    name = "slow"

    async def candidates(self, now: datetime, today: date) -> list[Any]:
        await asyncio.sleep(5)
        return []


def test_failing_source_keeps_the_last_set_with_its_old_built_at(tmp_path: Path) -> None:
    svc = service(tmp_path)
    svc.served(NOW, TODAY)
    failing = service(tmp_path, sources=[Boom()])
    later = NOW + timedelta(hours=1)
    result = asyncio.run(failing.refresh_once(lambda: later, lambda: TODAY))
    assert result.status == "failed" and failing.store.count() == 1
    assert failing.served(later, TODAY)["built_at"] == NOW.isoformat()


def test_second_refresh_while_one_runs_is_busy_and_stores_nothing(tmp_path: Path) -> None:
    svc = service(tmp_path, sources=[Slow()])
    svc.settings = replace(svc.settings, trends=replace(svc.settings.trends, refresh_timeout_s=0.3))

    async def both() -> tuple[str, str]:
        first = asyncio.create_task(svc.refresh_once(lambda: NOW, lambda: TODAY))
        await asyncio.sleep(0.05)
        second = await svc.refresh_once(lambda: NOW, lambda: TODAY)
        return second.status, (await first).status

    assert asyncio.run(both()) == ("busy", "timeout")
    assert svc.store.count() == 0


def test_refresh_over_the_timeout_stops_and_stores_nothing(tmp_path: Path) -> None:
    svc = service(tmp_path, sources=[Slow()])
    svc.settings = replace(svc.settings, trends=replace(svc.settings.trends, refresh_timeout_s=0.1))
    assert asyncio.run(svc.refresh_once(lambda: NOW, lambda: TODAY)).status == "timeout"
    assert svc.store.count() == 0


def test_settings_defaults_without_trends_table(tmp_path: Path) -> None:
    t = load_settings(write_config(tmp_path), env={}).trends
    assert (t.refresh, t.refresh_hours) == ("off", 8)


@pytest.mark.parametrize("hours", [5, 13])
def test_refresh_hours_outside_6_to_12_names_the_key(tmp_path: Path, hours: int) -> None:
    path = write_config(tmp_path, TOML + f"\n[trends]\nrefresh_hours = {hours}\n")
    with pytest.raises(ValueError, match="trends.refresh_hours"):
        load_settings(path, env={})


@pytest.mark.parametrize("hours", [6, 12])
def test_refresh_hours_edges_load(tmp_path: Path, hours: int) -> None:
    path = write_config(tmp_path, TOML + f"\n[trends]\nrefresh = \"manual\"\nrefresh_hours = {hours}\n")
    t = load_settings(path, env={}).trends
    assert (t.refresh, t.refresh_hours) == ("manual", hours)


def test_bad_refresh_mode_names_the_key(tmp_path: Path) -> None:
    path = write_config(tmp_path, TOML + '\n[trends]\nrefresh = "sometimes"\n')
    with pytest.raises(ValueError, match="trends.refresh"):
        load_settings(path, env={})


def test_shipped_config_refreshes_in_the_background() -> None:
    assert load_settings(Path("config/shopperbuddy.toml"), env={}).trends.refresh == "background"


def test_off_starts_no_background_task(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    app = create_app(make_settings(tmp_path), fake_model(), "demo", now_fn=lambda: NOW, today_fn=lambda: TODAY)
    with TestClient(app):
        assert app.state.trends.runs == 0


def test_background_refreshes_once_at_start_when_no_set(tmp_path: Path) -> None:
    import time

    from fastapi.testclient import TestClient

    base = make_settings(tmp_path)
    settings = replace(base, trends=replace(base.trends, refresh="background"))
    app = create_app(settings, fake_model(), "demo", now_fn=lambda: NOW, today_fn=lambda: TODAY)
    with TestClient(app):
        for _ in range(50):
            if app.state.trends.runs:
                break
            time.sleep(0.05)
        assert app.state.trends.runs == 1


def test_command_prints_one_line_per_product_and_a_summary(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = make_settings(tmp_path)
    code = main(["refresh"], settings=settings, clock=lambda: NOW, today_fn=lambda: TODAY)
    lines = capsys.readouterr().out.strip().splitlines()
    products = len(load_catalog().products)
    assert code == 0 and len(lines) == products + 1
    assert lines[-1].startswith("kept 3 ") and lines[-1].endswith("source sample")
    assert "sample:sony-wh1000xm5 kept" in lines


def test_command_exits_1_when_a_source_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["refresh"], settings=make_settings(tmp_path), clock=lambda: NOW, today_fn=lambda: TODAY, sources=[Boom()])
    assert code == 1 and "failed" in capsys.readouterr().err


def test_the_background_loop_survives_a_failing_store_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sqlite3

    svc = service(tmp_path)
    calls = {"save": 0, "sleep": 0}
    real_save = svc.store.save

    def flaky_save(*args: Any, **kwargs: Any) -> None:
        calls["save"] += 1
        if calls["save"] == 1:
            raise sqlite3.OperationalError("database is locked")
        real_save(*args, **kwargs)

    async def fake_sleep(seconds: float) -> None:
        calls["sleep"] += 1
        if calls["sleep"] >= 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(svc.store, "save", flaky_save)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(svc.background(lambda: NOW, lambda: TODAY))
    assert calls["save"] >= 2 and svc.store.count() == 1  # the second run stored a set
