"""Page data cache: the one place that decides when Home, History and Worth a look fetch again.

Rules (README "Page data cache"):
- Nothing cached yet (first open, restarted client): the page fetches while the loading screen shows.
- Older than [cache] deal_fresh_hours: served at once, refreshed in the background for the next run.
- A chat turn drops the chat list; a turn that showed a deal, or a saved profile, drops the offers too.
- Prices older than [cache] price_stale_days keep their own warning on the card (the API marks them).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from typing import Any

import httpx

RECENT = "recent"  # the chat list: Home's last chat and the History tab
OFFERS = "offers"  # the Worth a look cards
SUGGESTIONS = "suggestions"


@dataclass(frozen=True)
class Entry:
    value: Any
    fetched_at: float


_entries: dict[tuple[str, str], Entry] = {}
_refreshing: set[tuple[str, str]] = set()
_lock = threading.Lock()


@cache
def max_age_s(base_url: str) -> float:
    """[cache] deal_fresh_hours, as the API reports it in GET /health (the client never reads backend config)."""
    response = httpx.get(f"{base_url}/health", timeout=10)
    response.raise_for_status()
    return float(response.json()["deal_fresh_hours"]) * 3600.0


def is_cold(base_url: str) -> bool:
    """True until the chat list has been fetched once: the loading screen shows."""
    with _lock:
        return (base_url, RECENT) not in _entries


def get(base_url: str, name: str, fetch: Callable[[], Any], now: Callable[[], float] = time.time,
        background: bool = True) -> Any:
    """The cached value, fetched first when there is none. An empty answer (None) is never kept."""
    key = (base_url, name)
    with _lock:
        entry = _entries.get(key)
    if entry is None:
        value = fetch()
        if value is not None:
            with _lock:
                _entries[key] = Entry(value, now())
        return value
    if now() - entry.fetched_at > max_age_s(base_url):
        _refresh(key, fetch, now, background)
    return entry.value


def _refresh(key: tuple[str, str], fetch: Callable[[], Any], now: Callable[[], float], background: bool) -> None:
    with _lock:
        if key in _refreshing:
            return
        _refreshing.add(key)

    def run() -> None:
        try:
            value = fetch()
            if value is not None:
                with _lock:
                    _entries[key] = Entry(value, now())
        except Exception:  # keep serving the old value; the next read tries again
            pass
        finally:
            with _lock:
                _refreshing.discard(key)

    if background:
        threading.Thread(target=run, daemon=True).start()
    else:
        run()


def drop(base_url: str, *names: str) -> None:
    """An event made these stale for sure: the next read fetches again before drawing."""
    with _lock:
        for name in names:
            _entries.pop((base_url, name), None)


def clear() -> None:
    with _lock:
        _entries.clear()
