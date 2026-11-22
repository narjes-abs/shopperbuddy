"""Cached deals and price history, kept in the app SQLite file (MVP 06).

A cached deal is the card of a best deal, kept with the time it was found. It is reused
while it is inside the freshness window from the config. Every clock is an argument.
Expired rows stay until the next save for the same key overwrites them: at most one row
per product and set of held benefits.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from shopperbuddy.conversations import stamp
from shopperbuddy.pricing import Offer


@dataclass(frozen=True)
class PricePoint:
    shop: str
    price: Decimal
    found_on: date


@dataclass(frozen=True)
class CachedDeal:
    card: dict[str, Any]
    saved_at: datetime


def deal_key(product_id: str, held_benefit_ids: Iterable[str]) -> str:
    """One cache entry per product and set of held benefits: the total depends on both."""
    return f"{product_id}|{','.join(sorted(set(held_benefit_ids)))}"


def stale_warning(shop: str, found_on: date, today: date, stale_after_days: int) -> str | None:
    """A visible warning when the price is older than `stale_after_days` (the limit is fresh)."""
    age = (today - found_on).days
    if age <= stale_after_days:
        return None
    return (
        f"The best price ({shop}) is {age} days old (found {found_on.isoformat()}). "
        "Check the shop before you buy."
    )


class DealCache:
    """Tables `cached_deal` and `price_history`."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS cached_deal (key TEXT PRIMARY KEY, card TEXT, saved_at TEXT)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS price_history ("
            "product_id TEXT, shop TEXT, found_on TEXT, price TEXT, "
            "PRIMARY KEY (product_id, shop, found_on))"
        )
        return conn

    def save_deal(self, key: str, card: dict[str, Any], now: datetime) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO cached_deal (key, card, saved_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET card = excluded.card, saved_at = excluded.saved_at",
                (key, json.dumps(card), stamp(now)),
            )

    def cached_deal(self, key: str, now: datetime, fresh_hours: int) -> CachedDeal | None:
        """The deal saved under `key`, only while `now` is at most `fresh_hours` after it."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT card, saved_at FROM cached_deal WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        saved_at = datetime.fromisoformat(row[1])
        if fresh_hours == 0 or now - saved_at > timedelta(hours=fresh_hours):  # 0: never reuse
            return None
        return CachedDeal(json.loads(row[0]), saved_at)

    def record_prices(self, offers: Iterable[Offer]) -> None:
        """Keep each (product, shop, price date) once; the same day again replaces the price."""
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                "INSERT OR REPLACE INTO price_history (product_id, shop, found_on, price) "
                "VALUES (?, ?, ?, ?)",
                [(o.product_id, o.shop, o.found_on.isoformat(), str(o.price)) for o in offers],
            )

    def price_history(self, product_id: str) -> list[PricePoint]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT shop, price, found_on FROM price_history WHERE product_id = ? "
                "ORDER BY found_on, shop",
                (product_id,),
            ).fetchall()
        return [PricePoint(shop, Decimal(price), date.fromisoformat(day)) for shop, price, day in rows]
