"""The page data cache: when Home, History and Worth a look fetch again."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest

import data_cache
from data_cache import OFFERS, RECENT
from test_streamlit_app import page_text, run_app

URL = "http://test"


@pytest.fixture(autouse=True)
def one_day(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(data_cache, "max_age_s", lambda base_url: 24 * 3600.0)


def counting(values: list[Any]) -> tuple[list[int], Callable[[], Any]]:
    calls = [0]

    def fetch() -> Any:
        calls[0] += 1
        return values[min(calls[0], len(values)) - 1]

    return calls, fetch


def test_a_fresh_entry_is_served_from_the_cache() -> None:
    calls, fetch = counting(["v1", "v2"])
    assert data_cache.get(URL, OFFERS, fetch, now=lambda: 0.0) == "v1"
    assert data_cache.get(URL, OFFERS, fetch, now=lambda: 60.0) == "v1"
    assert calls == [1]


def test_an_expired_entry_is_served_then_refreshed_for_the_next_read() -> None:
    calls, fetch = counting(["v1", "v2"])
    later = data_cache.max_age_s(URL) + 1
    data_cache.get(URL, OFFERS, fetch, now=lambda: 0.0)
    assert data_cache.get(URL, OFFERS, fetch, now=lambda: later, background=False) == "v1"
    assert data_cache.get(URL, OFFERS, fetch, now=lambda: later) == "v2"
    assert calls == [2]


def test_the_api_reports_deal_fresh_hours_from_the_config(api_url: str) -> None:
    assert httpx.get(f"{api_url}/health").json()["deal_fresh_hours"] == 24


def test_a_failed_fetch_is_never_kept() -> None:
    calls, fetch = counting([None, "v1"])
    assert data_cache.get(URL, OFFERS, fetch) is None
    assert data_cache.get(URL, OFFERS, fetch) == "v1"


def test_dropping_fetches_again_and_the_loading_screen_shows_only_when_cold() -> None:
    calls, fetch = counting([["a"], ["a", "b"]])
    assert data_cache.is_cold(URL)
    data_cache.get(URL, RECENT, fetch)
    assert not data_cache.is_cold(URL)
    data_cache.drop(URL, RECENT)
    assert data_cache.get(URL, RECENT, fetch) == ["a", "b"]


def test_a_turn_that_found_a_deal_drops_the_chat_list_and_the_offers(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    httpx.put(f"{api_url}/profile", json={"benefits_answered": True}).raise_for_status()
    at = run_app(api_url, monkeypatch)
    assert not data_cache.is_cold(api_url)
    stale: dict[str, Any] = {"cards": []}
    data_cache.drop(api_url, OFFERS)
    data_cache.get(api_url, OFFERS, lambda: stale)
    at = at.chat_input[0].set_value("Best price for Sony WH-1000XM5").run()
    assert "Total cost" in page_text(at)
    assert (api_url, OFFERS) not in data_cache._entries
    assert (api_url, RECENT) not in data_cache._entries
    assert httpx.get(f"{api_url}/conversations").json()["conversations"]
