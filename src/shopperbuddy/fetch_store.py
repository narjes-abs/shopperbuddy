"""The fetch cache and source health, in the app SQLite file (UX 17b).

Tables `fetch_cache(url, fetched_at, status, body)` and `source_health(source_id, failed_runs,
paused, last_reason)`. Every method takes the time as an argument (an injected clock). No
network code lives here, so the module does not import `httpx`.
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

PURGE_AFTER = timedelta(days=2)  # older than any time-to-live: never read again


@dataclass(frozen=True)
class Health:
    failed_runs: int = 0
    paused: bool = False
    last_reason: str | None = None


class FetchStore:
    """A connection per call, like the other stores in the app file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS fetch_cache (url TEXT PRIMARY KEY, fetched_at TEXT NOT NULL, "
            "status INTEGER NOT NULL, body BLOB NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS source_health (source_id TEXT PRIMARY KEY, "
            "failed_runs INTEGER NOT NULL, paused INTEGER NOT NULL, last_reason TEXT)"
        )
        return conn

    def cached(self, url: str, now: datetime, ttl_hours: int) -> bytes | None:
        """The kept body when it is younger than `ttl_hours` (exactly that old is expired)."""
        with self._connect() as conn:
            row = conn.execute("SELECT fetched_at, body FROM fetch_cache WHERE url = ?", (url,)).fetchone()
        if row is None or now - datetime.fromisoformat(row[0]) >= timedelta(hours=ttl_hours):
            return None
        return bytes(row[1])

    def keep(self, url: str, now: datetime, body: bytes) -> None:
        """Keep a 200 answer. Only 200 answers are kept."""
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO fetch_cache (url, fetched_at, status, body) VALUES (?,?,?,?)",
                (url, now.isoformat(), 200, body),
            )
            conn.execute("DELETE FROM fetch_cache WHERE fetched_at < ?", ((now - PURGE_AFTER).isoformat(),))

    def health(self, source_id: str) -> Health:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT failed_runs, paused, last_reason FROM source_health WHERE source_id = ?", (source_id,)
            ).fetchone()
        return Health() if row is None else Health(row[0], bool(row[1]), row[2])

    def record_run(self, source_id: str, ok: bool, reason: str | None, pause_after: int) -> Health:
        """A good run sets `failed_runs` to 0; `pause_after` failed runs in a row pause the source."""
        before = self.health(source_id)
        failed = 0 if ok else before.failed_runs + 1
        paused = before.paused or (not ok and failed >= pause_after)
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO source_health (source_id, failed_runs, paused, last_reason) VALUES (?,?,?,?)",
                (source_id, failed, int(paused), None if ok else reason),
            )
        return Health(failed, paused, None if ok else reason)

    def resume(self, source_id: str) -> bool:
        """Clear `paused` and `failed_runs`. False when the id has no health row."""
        with self._connect() as conn:
            cursor = conn.execute(
                "UPDATE source_health SET paused = 0, failed_runs = 0 WHERE source_id = ?", (source_id,)
            )
        return cursor.rowcount > 0
