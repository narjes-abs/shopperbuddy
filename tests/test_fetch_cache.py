"""UX 17b (seams 5, 6): the fetch cache, source health, the resume command and the probe.
Every test uses httpx.MockTransport and a fake clock; none touches the network."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from shopperbuddy.config import TrendSettings, TrendSource
from shopperbuddy.fetch_store import FetchStore
from shopperbuddy.fetching import PoliteFetcher, main

UA = "TestAgent/1.0 (+https://example.com/x)"
SRC = TrendSource(id="s", kind="page", url="https://shop.test/deals", country="DE", trust=Decimal("0.6"),
                  terms_ok=True, link_hosts=("shop.test",))
T0 = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)
PAGE = "https://shop.test/deals"
ROBOTS = "https://shop.test/robots.txt"


class Run:
    """One run: a fetcher over a scripted transport, sharing the store file and the clock."""

    def __init__(self, path: Path, now: datetime, routes: Mapping[str, httpx.Response] | None = None,
                 **changes: object) -> None:
        self.seen: list[httpx.Request] = []
        self.routes = routes or {}
        self.store = FetchStore(path)
        settings = TrendSettings(user_agent=UA, min_interval_s=0, **changes)  # type: ignore[arg-type]
        self.fetcher = PoliteFetcher(settings, httpx.MockTransport(self.handle), lambda: 0.0, lambda s: None,
                                     store=self.store, now_fn=lambda: now)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        found = self.routes.get(str(request.url))
        if found is not None:
            return found
        return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200, text="body")

    def urls(self) -> list[str]:
        return [str(r.url) for r in self.seen]


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "app.sqlite"


@pytest.mark.parametrize(("later", "sent"), [
    (timedelta(hours=5, minutes=59), False),
    (timedelta(hours=6), True),  # the edge: a body is reused for less than 6 hours
    (timedelta(hours=6, minutes=1), True),
])
def test_a_page_is_reused_for_six_hours(db: Path, later: timedelta, sent: bool) -> None:
    Run(db, T0).fetcher.fetch(SRC, PAGE)
    again = Run(db, T0 + later)
    result = again.fetcher.fetch(SRC, PAGE)
    assert result.body == b"body"
    assert (PAGE in again.urls()) is sent


def test_robots_is_reused_for_a_day(db: Path) -> None:
    routes = {ROBOTS: httpx.Response(200, text="User-agent: *\nAllow: /\n")}
    Run(db, T0, routes).fetcher.fetch(SRC, PAGE)
    inside = Run(db, T0 + timedelta(hours=23, minutes=59), routes)
    inside.fetcher.fetch(SRC, "https://shop.test/other")
    assert ROBOTS not in inside.urls()
    outside = Run(db, T0 + timedelta(hours=24, minutes=1), routes)
    outside.fetcher.fetch(SRC, "https://shop.test/third")
    assert ROBOTS in outside.urls()


def test_a_cached_robots_still_disallows(db: Path) -> None:
    routes = {ROBOTS: httpx.Response(200, text="User-agent: *\nDisallow: /deals\n")}
    Run(db, T0, routes).fetcher.fetch(SRC, "https://shop.test/ok")
    again = Run(db, T0 + timedelta(hours=1), routes)
    assert again.fetcher.fetch(SRC, PAGE).skip == "robots_disallow"
    assert again.seen == []


def test_a_500_is_not_cached_and_a_reused_body_is_not_a_fetch(db: Path) -> None:
    run = Run(db, T0, {"https://shop.test/bad": httpx.Response(500)}, max_fetches_per_run=3)  # robots + 2 GETs
    assert run.fetcher.fetch(SRC, "https://shop.test/bad").skip == "http_500"
    assert run.fetcher.fetch(SRC, "https://shop.test/bad").skip == "http_500"  # asked again: not cached
    assert run.urls().count("https://shop.test/bad") == 2
    other = Run(db, T0, max_fetches_per_run=3)
    for _ in range(3):  # one sent (with robots.txt: 2 requests), two reused: no request
        assert other.fetcher.fetch(SRC, "https://shop.test/a").body == b"body"
    assert other.fetcher.fetch(SRC, "https://shop.test/b").body == b"body"  # the third request
    assert other.fetcher.fetch(SRC, "https://shop.test/c").skip == "run_limit"


def test_three_failures_skip_the_source_for_the_rest_of_the_run(db: Path) -> None:
    run = Run(db, T0, {f"https://shop.test/{n}": httpx.Response(500) for n in "abcd"})
    assert [run.fetcher.fetch(SRC, f"https://shop.test/{n}").skip for n in "abc"] == ["http_500"] * 3
    before = len(run.seen)
    assert run.fetcher.fetch(SRC, "https://shop.test/d").skip == "source_skipped"
    assert len(run.seen) == before


def test_two_failures_do_not_skip(db: Path) -> None:
    run = Run(db, T0, {f"https://shop.test/{n}": httpx.Response(500) for n in "ab"})
    run.fetcher.fetch(SRC, "https://shop.test/a")
    run.fetcher.fetch(SRC, "https://shop.test/b")
    assert run.fetcher.fetch(SRC, "https://shop.test/c").body == b"body"


def failed_run(db: Path, now: datetime) -> Run:
    run = Run(db, now, {PAGE: httpx.Response(500)})
    run.fetcher.fetch(SRC, PAGE)
    run.fetcher.finish_run()
    return run


def test_three_failed_runs_in_a_row_pause_the_source(db: Path) -> None:
    for day in range(3):
        failed_run(db, T0 + timedelta(days=day))
    assert FetchStore(db).health("s").paused is True
    after = Run(db, T0 + timedelta(days=3))
    assert after.fetcher.fetch(SRC, PAGE).skip == "source_paused"
    assert after.seen == []
    assert after.fetcher.report()["s"]["paused"] is True


def test_a_good_run_in_between_resets_the_count(db: Path) -> None:
    failed_run(db, T0)
    failed_run(db, T0 + timedelta(days=1))
    good = Run(db, T0 + timedelta(days=2))
    good.fetcher.fetch(SRC, PAGE)
    good.fetcher.finish_run()
    assert FetchStore(db).health("s").failed_runs == 0
    failed_run(db, T0 + timedelta(days=3))
    failed_run(db, T0 + timedelta(days=4))
    assert FetchStore(db).health("s").paused is False


def test_a_run_that_ends_skipped_counts_as_failed(db: Path) -> None:
    run = Run(db, T0, {f"https://shop.test/{n}": httpx.Response(500) for n in "abc"})
    for n in "abc":
        run.fetcher.fetch(SRC, f"https://shop.test/{n}")
    run.fetcher.finish_run()
    assert FetchStore(db).health("s").failed_runs == 1


def test_the_run_report_counts_sent_reused_and_failures(db: Path) -> None:
    Run(db, T0).fetcher.fetch(SRC, "https://shop.test/a")
    run = Run(db, T0 + timedelta(hours=1), {"https://shop.test/bad": httpx.Response(500)})
    run.fetcher.fetch(SRC, "https://shop.test/a")
    run.fetcher.fetch(SRC, "https://shop.test/bad")
    assert run.fetcher.report() == {"s": {"sent": 1, "reused": 1, "failures": 1, "paused": False}}


def test_the_store_is_optional(db: Path) -> None:
    settings = TrendSettings(user_agent=UA, min_interval_s=0)
    fetcher = PoliteFetcher(settings, httpx.MockTransport(lambda r: httpx.Response(404 if r.url.path == "/robots.txt" else 200, text="x")),
                            lambda: 0.0, lambda s: None)
    assert fetcher.fetch(SRC, PAGE).body == b"x"
    fetcher.finish_run()
    assert not db.exists()


def test_settings_defaults() -> None:
    s = TrendSettings()
    assert (s.body_ttl_hours, s.robots_ttl_hours, s.failures_per_run, s.failed_runs_to_pause) == (6, 24, 3, 3)


def test_resume_clears_a_paused_source(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for day in range(3):
        failed_run(db, T0 + timedelta(days=day))
    assert main(["resume", "s"], app_path=db, trends=TrendSettings()) == 0
    health = FetchStore(db).health("s")
    assert (health.paused, health.failed_runs) == (False, 0)
    assert capsys.readouterr().out.count("\n") == 1


def test_resume_of_an_unknown_id_exits_one(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["resume", "nope"], app_path=db, trends=TrendSettings()) == 1
    assert "nope" in capsys.readouterr().err


def tables(db: Path) -> list[str]:
    if not db.exists():
        return []
    with sqlite3.connect(db) as conn:
        return [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")]


class Probe:
    def __init__(self, db: Path, routes: Mapping[str, httpx.Response]) -> None:
        self.seen: list[httpx.Request] = []
        self.routes = routes
        self.db = db

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        return self.routes.get(str(request.url), httpx.Response(404))

    def run(self, url: str, *extra: str) -> int:
        settings = TrendSettings(user_agent=UA, min_interval_s=0)
        return main(["probe", url, *extra], app_path=self.db, trends=settings, transport=httpx.MockTransport(self.handle))


FIXTURES = Path(__file__).parent / "fixtures"


def test_probe_reports_offer_fields_of_a_json_ld_page(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    probe = Probe(db, {"https://shop.test/p": httpx.Response(200, text=(FIXTURES / "probe_offer.html").read_text())})
    assert probe.run("https://shop.test/p", "--send") == 0
    out = capsys.readouterr().out
    assert "robots: allowed" in out and "status: 200" in out
    assert "price fields: price, priceCurrency, availability, priceValidUntil, listPrice" in out
    assert len(probe.seen) <= 2 and tables(db) == []


def test_probe_reports_no_fields_on_a_plain_page(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    probe = Probe(db, {"https://shop.test/p": httpx.Response(200, text=(FIXTURES / "probe_plain.html").read_text())})
    probe.run("https://shop.test/p", "--send")
    assert "price fields: none" in capsys.readouterr().out


def test_probe_reads_feed_item_fields(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    probe = Probe(db, {"https://shop.test/f": httpx.Response(200, text=(FIXTURES / "probe_feed.xml").read_text())})
    probe.run("https://shop.test/f", "--send")
    assert "price fields: price, sale_price, availability" in capsys.readouterr().out


def test_probe_stops_at_a_disallowing_robots(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    probe = Probe(db, {ROBOTS: httpx.Response(200, text="User-agent: *\nDisallow: /p\n")})
    assert probe.run("https://shop.test/p", "--send") == 0
    assert "robots: disallowed" in capsys.readouterr().out
    assert [str(r.url) for r in probe.seen] == [ROBOTS]


def test_probe_without_send_is_dry(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    probe = Probe(db, {})
    assert probe.run("https://shop.test/p") == 0
    assert probe.seen == [] and "dry run" in capsys.readouterr().out


def test_probe_does_not_follow_a_redirect(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    probe = Probe(db, {"https://shop.test/p": httpx.Response(301, headers={"location": "https://shop.test/q"})})
    probe.run("https://shop.test/p", "--send")
    assert len(probe.seen) == 2 and "status: 301" in capsys.readouterr().out


def test_probe_refuses_a_private_address_without_a_request(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    probe = Probe(db, {})
    assert probe.run("https://127.0.0.1/admin", "--send") == 1
    assert probe.seen == [] and "refused: private_address" in capsys.readouterr().out
