"""Trend store and refresh: sets are built by a refresh, kept in the app SQLite file, served at once.

Table `trend_sets(id, built_at, source, profile_key, cards, report)`; the newest 5 rows stay.
Everything takes the time as an argument (an injected clock), like `today_fn` in the tools.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sqlite3
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from shopperbuddy.catalog import Catalog
from shopperbuddy.config import Settings
from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.profile import ProfileStore
from shopperbuddy.trends import Candidate, TrendRules, catalog_candidates, pick

KEEP_ROWS = 5
log = logging.getLogger(__name__)
PRICES_KEPT_DAYS = 90


@dataclass(frozen=True)
class StoredSet:
    id: int
    built_at: datetime
    source: str  # "sample" or "live"
    profile_key: str
    cards: list[dict[str, Any]]
    report: list[dict[str, str]]


class TrendStore:
    """Table `trend_sets`; a connection per call, like the other stores in the app file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS prices_seen (day TEXT NOT NULL, item_id TEXT NOT NULL, "
            "source_id TEXT NOT NULL, amount TEXT NOT NULL, currency TEXT NOT NULL, PRIMARY KEY (day, item_id))"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS trend_sets (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "built_at TEXT NOT NULL, source TEXT NOT NULL, profile_key TEXT NOT NULL, "
            "cards TEXT NOT NULL, report TEXT NOT NULL)"
        )
        return conn

    def save(
        self, built_at: datetime, source: str, profile_key: str,
        cards: Sequence[dict[str, Any]], report: Sequence[dict[str, str]],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO trend_sets (built_at, source, profile_key, cards, report) VALUES (?,?,?,?,?)",
                (built_at.isoformat(), source, profile_key, json.dumps(list(cards)), json.dumps(list(report))),
            )
            conn.execute(
                "DELETE FROM trend_sets WHERE id NOT IN (SELECT id FROM trend_sets ORDER BY id DESC LIMIT ?)",
                (KEEP_ROWS,),
            )

    def newest(self, source: str | None = None) -> StoredSet | None:
        query = "SELECT id, built_at, source, profile_key, cards, report FROM trend_sets"
        args: tuple[str, ...] = ()
        if source is not None:
            query += " WHERE source = ?"
            args = (source,)
        with self._connect() as conn:
            row = conn.execute(query + " ORDER BY id DESC LIMIT 1", args).fetchone()
        if row is None:
            return None
        return StoredSet(row[0], datetime.fromisoformat(row[1]), row[2], row[3], json.loads(row[4]), json.loads(row[5]))

    def sets(self) -> list[StoredSet]:
        """The kept sets, newest first."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, built_at, source, profile_key, cards, report FROM trend_sets ORDER BY id DESC"
            ).fetchall()
        return [StoredSet(r[0], datetime.fromisoformat(r[1]), r[2], r[3], json.loads(r[4]), json.loads(r[5])) for r in rows]

    def record_prices(self, day: date, rows: Sequence[tuple[str, str, Decimal, str]]) -> None:
        """One row per item per day (`item_id, source_id, amount, currency`); a second write the same
        day adds none. Rows older than 90 days go. Nothing reads them yet (they feed `lowest_seen`)."""
        with self._connect() as conn:
            conn.executemany(
                "INSERT OR IGNORE INTO prices_seen (day, item_id, source_id, amount, currency) VALUES (?,?,?,?,?)",
                [(day.isoformat(), i, s, str(a), c) for i, s, a, c in rows],
            )
            conn.execute("DELETE FROM prices_seen WHERE day < ?", ((day - timedelta(days=PRICES_KEPT_DAYS)).isoformat(),))

    def prices_seen_count(self, day: date) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM prices_seen WHERE day = ?", (day.isoformat(),)).fetchone()[0])

    def count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM trend_sets").fetchone()[0])


def default_live_sources(settings: Settings, currency: str) -> list[Source]:
    """The feed adapter, when a configured feed has `terms_ok`; none otherwise. The outside-request
    modules are imported here, at run time, so a request handler never reaches them."""
    if not any(s.terms_ok for s in settings.trends.sources):
        return []
    from shopperbuddy.fetch_store import FetchStore
    from shopperbuddy.fetching import PoliteFetcher
    from shopperbuddy.trend_feeds import LiveSource

    trends = settings.trends
    return [LiveSource(trends, lambda: PoliteFetcher.live(trends, FetchStore(settings.app_path)), currency)]


class Source(Protocol):
    name: str

    async def candidates(self, now: datetime, today: date) -> list[Candidate]: ...


@dataclass(frozen=True)
class RefreshResult:
    status: str  # "ok", "busy", "failed" or "timeout"
    report: tuple[dict[str, str], ...] = ()
    kept: int = 0
    dropped: int = 0
    source: str = "sample"


class SampleSource:
    name = "sample"

    def __init__(self, catalog: Catalog, profiles: ProfileStore, thresholds: SavingThresholds) -> None:
        self._args = (catalog, profiles, thresholds)

    async def candidates(self, now: datetime, today: date) -> list[Candidate]:
        catalog, profiles, thresholds = self._args
        return catalog_candidates(catalog, profiles.load(), today, now, thresholds)


class TrendService:
    def __init__(
        self,
        settings: Settings,
        catalog: Catalog,
        profiles: ProfileStore,
        thresholds: SavingThresholds,
        sources: Sequence[Source] | None = None,
        live_sources: Sequence[Source] | None = None,
    ) -> None:
        self.settings = settings
        self.catalog = catalog
        self.profiles = profiles
        self.thresholds = thresholds
        self.store = TrendStore(settings.app_path)
        if live_sources is None:
            live_sources = default_live_sources(settings, catalog.currency)
        self.sources: Sequence[Source] = sources or [*live_sources, SampleSource(catalog, profiles, thresholds)]
        self.runs = 0
        self._running = asyncio.Lock()

    def profile_key(self, today: date) -> str:
        return ",".join(sorted(self.profiles.load().held_benefit_ids)) + "|" + today.isoformat()

    def _rules(self, max_cards: int) -> TrendRules:
        rules = TrendRules.from_settings(self.settings.trends, self.thresholds, self.catalog.currency)
        return replace(rules, max_cards=max_cards)

    def _too_old(self, built_at: datetime, now: datetime) -> bool:
        return now - built_at > timedelta(hours=self.settings.trends.refresh_hours)

    def _store_picked(
        self, now: datetime, today: date, candidates: list[Candidate], source_report: Sequence[dict[str, str]] = ()
    ) -> RefreshResult:
        picked = pick(candidates, self._rules(self.settings.trends.keep_per_set), today)
        source = "live" if any(not c.sample for c in picked.cards) else "sample"  # one kind per set
        report = tuple(source_report) + tuple({"id": r.id, "result": r.result} for r in picked.report)
        self.store.record_prices(
            today, [(c.id, str(c.source.get("id", "")), c.amount, c.currency) for c in candidates if c.live and c.amount > 0]
        )
        self.store.save(now, source, self.profile_key(today), [c.to_json() for c in picked.cards], report)
        kept = len(picked.cards)
        return RefreshResult("ok", report, kept, len(picked.report) - kept, source)

    def _rebuild_sample_if_needed(self, now: datetime, today: date) -> None:
        newest = self.store.newest()
        if newest is not None and newest.source == "live":
            return  # a live set is replaced by a refresh, never by a request
        if (
            newest is None
            or self._too_old(newest.built_at, now)
            or newest.profile_key != self.profile_key(today)
        ):
            candidates = catalog_candidates(self.catalog, self.profiles.load(), today, now, self.thresholds)
            self._store_picked(now, today, candidates)

    def served(self, now: datetime, today: date) -> dict[str, Any]:
        """The newest set without the expired cards, limited as `[trends]` says. Fetches nothing."""
        self._rebuild_sample_if_needed(now, today)
        newest = self.store.newest()
        assert newest is not None
        rules = self._rules(self.settings.trends.max_cards)
        shown: list[dict[str, Any]] = []
        per_category: dict[str, int] = {}
        for card in newest.cards:
            if datetime.fromisoformat(card["expires_at"]) <= now:
                continue
            if len(shown) >= rules.max_cards or per_category.get(card["category"], 0) >= rules.max_per_category:
                continue
            shown.append(card)
            per_category[card["category"]] = per_category.get(card["category"], 0) + 1
        return {
            "cards": shown,
            "source": newest.source,
            "built_at": newest.built_at.isoformat(),
            "stale": newest.source == "live" and self._too_old(newest.built_at, now),
        }

    def card(self, card_id: str) -> dict[str, Any] | None:
        """One card from the kept sets, newest set first. The caller checks `expires_at`."""
        for stored in self.store.sets():
            for card in stored.cards:
                if card["id"] == card_id:
                    return card
        return None

    def needs_refresh(self, now: datetime) -> bool:
        newest = self.store.newest()
        return newest is None or self._too_old(newest.built_at, now)

    async def refresh_once(
        self, clock: Callable[[], datetime], today_fn: Callable[[], date] | None = None
    ) -> RefreshResult:
        if self._running.locked():
            return RefreshResult("busy")
        async with self._running:
            self.runs += 1
            now = clock()
            today = today_fn() if today_fn else now.date()

            source_report: list[dict[str, str]] = []

            async def gather() -> list[Candidate]:
                found: list[Candidate] = []
                for source in self.sources:
                    found.extend(await source.candidates(now, today))
                    source_report.extend(getattr(source, "report", ()))
                return found

            try:
                candidates = await asyncio.wait_for(gather(), self.settings.trends.refresh_timeout_s)
            except TimeoutError:
                return RefreshResult("timeout")
            except Exception as error:  # a failing source keeps the last good set
                log.warning("trend refresh failed while reading sources: %s", type(error).__name__)
                return RefreshResult("failed")
            try:
                return self._store_picked(now, today, candidates, source_report)
            except Exception as error:  # e.g. a locked database: the last good set stays
                log.warning("trend refresh failed while storing the set: %s", type(error).__name__)
                return RefreshResult("failed")

    async def background(self, clock: Callable[[], datetime], today_fn: Callable[[], date]) -> None:
        """Refresh once at start when the newest set is older, then every `refresh_hours`."""
        try:
            if self.needs_refresh(clock()):
                await self.refresh_once(clock, today_fn)
        except Exception as error:  # the loop below must still start
            log.warning("first trend refresh failed: %s", type(error).__name__)
        while True:
            await asyncio.sleep(self.settings.trends.refresh_hours * 3600)
            try:
                await self.refresh_once(clock, today_fn)
            except Exception as error:
                log.warning("trend refresh failed: %s", type(error).__name__)


def main(
    argv: Sequence[str] | None = None,
    settings: Settings | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    today_fn: Callable[[], date] = date.today,
    sources: Sequence[Source] | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m shopperbuddy.trends")
    parser.add_argument("command", choices=["refresh"])
    parser.parse_args(argv)
    from shopperbuddy.catalog import load_catalog
    from shopperbuddy.config import load_settings

    settings = settings or load_settings()
    service = TrendService(
        settings, load_catalog(settings.snapshot_path), ProfileStore(settings.app_path),
        SavingThresholds(settings.big_saving_share, settings.big_saving_amount, settings.runner_up_margin),
        sources,
    )
    result = asyncio.run(service.refresh_once(clock, today_fn))
    if result.status != "ok":
        print(f"refresh {result.status}", file=sys.stderr)
        return 1
    for line in result.report:
        print(f"{line['id']} {line['result']}")
    print(f"kept {result.kept} dropped {result.dropped} source {result.source}")
    return 0
