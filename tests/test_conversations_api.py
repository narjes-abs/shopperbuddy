"""The conversation index: `GET /conversations`, written by each turn (UX 01)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from test_api import RaisingChatModel, make_settings, parse_sse

from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.config import Settings

SONY = "Best price for Sony WH-1000XM5"
FLIGHTS = "Headphones for flights under €300"
T0 = datetime(2026, 11, 22, 17, 0, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, minutes: int) -> None:
        self.now += timedelta(minutes=minutes)


def make_client(settings: Settings, clock: Callable[[], datetime]) -> TestClient:
    app = create_app(settings, DemoChatModel(catalog=load_catalog()), "demo", now_fn=clock)
    return TestClient(app)


def post(client: TestClient, text: str, conversation_id: str = "c1") -> list[tuple[str, Any]]:
    response = client.post(f"/conversations/{conversation_id}/messages", json={"text": text})
    return parse_sse(response.text)


def answered(client: TestClient) -> None:
    client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})


def listed(client: TestClient, query: str = "") -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get(f"/conversations{query}").json()["conversations"]
    return items


def test_a_deal_turn_lists_the_conversation_with_its_last_result(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path), FakeClock()) as client:
        answered(client)
        post(client, SONY)
        (item,) = listed(client)
    assert item["id"] == "c1"
    assert item["title"] == SONY
    assert item["about"] is None
    assert item["updated_at"] == "2026-11-22T17:00:00Z"
    assert item["last_result"] == {
        "type": "deal",
        "product_name": "Sony WH-1000XM5",
        "total_cost": "268.99",
        "currency": "EUR",
        "shop": "AudioHub",
        "found_on": "2026-11-20",
        "reference_amount": "289.99",  # copied from the deal card: the next shop's total
        "saving_amount": "21.00",
    }


def test_a_compare_turn_keeps_the_best_fit(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path), FakeClock()) as client:
        answered(client)
        post(client, FLIGHTS)
        (item,) = listed(client)
    assert item["last_result"]["type"] == "compare"
    assert item["last_result"]["product_name"] == "Sennheiser Momentum 4"
    assert item["last_result"]["total_cost"] == "238.99"


def test_a_later_turn_without_a_card_keeps_the_result_and_moves_updated_at(
    tmp_path: Path,
) -> None:
    clock = FakeClock()
    with make_client(make_settings(tmp_path), clock) as client:
        answered(client)
        post(client, SONY)
        (before,) = listed(client)
        clock.advance(90)
        post(client, "hello")
        (after,) = listed(client)
    assert after["last_result"] == before["last_result"]
    assert after["title"] == SONY
    assert after["updated_at"] == "2026-11-22T18:30:00Z"


def test_conversations_come_back_newest_first_and_limit_is_checked(tmp_path: Path) -> None:
    clock = FakeClock()
    with make_client(make_settings(tmp_path), clock) as client:
        post(client, "first one", "old")
        clock.advance(5)
        post(client, "second one", "new")
        both = listed(client)
        one = listed(client, "?limit=1")
        zero = client.get("/conversations?limit=0")
        over = client.get("/conversations?limit=51")
        top = client.get("/conversations?limit=50")
    assert [i["id"] for i in both] == ["new", "old"]
    assert [i["id"] for i in one] == ["new"]
    assert zero.status_code == 422
    assert over.status_code == 422
    assert top.status_code == 200


def test_the_default_limit_is_twenty(tmp_path: Path) -> None:
    clock = FakeClock()
    with make_client(make_settings(tmp_path), clock) as client:
        for n in range(21):
            clock.advance(1)
            post(client, f"message {n}", f"c{n}")
        assert len(listed(client)) == 20


def test_a_long_first_message_is_cut_to_sixty_characters(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path), FakeClock()) as client:
        post(client, "x" * 100)
        (item,) = listed(client)
    assert item["title"] == "x" * 59 + "…"
    assert len(item["title"]) == 60


@pytest.mark.parametrize(
    ("text", "title"),
    [
        ("y" * 60, "y" * 60),  # exactly 60: not cut
        ("  two\n\n words\t here ", "two words here"),  # white space collapsed
    ],
)
def test_title_edges(tmp_path: Path, text: str, title: str) -> None:
    with make_client(make_settings(tmp_path), FakeClock()) as client:
        post(client, text)
        (item,) = listed(client)
    assert item["title"] == title


def test_the_title_stays_the_first_message(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path), FakeClock()) as client:
        post(client, "first words")
        post(client, "second words")
        (item,) = listed(client)
    assert item["title"] == "first words"


def test_a_new_app_on_the_same_files_returns_the_same_list(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    clock = FakeClock()
    with make_client(settings, clock) as client_a:
        answered(client_a)
        post(client_a, SONY)
        before = listed(client_a)
    with make_client(settings, clock) as client_b:
        after = listed(client_b)
    assert after == before


def test_a_conversation_only_in_the_threads_file_is_listed_after_start(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    clock = FakeClock()
    with make_client(settings, clock) as client_a:
        answered(client_a)
        post(client_a, SONY)
        before = listed(client_a)
    settings.app_path.unlink()  # the index table goes; the threads file stays
    with make_client(settings, FakeClock()) as client_b:
        client_b.put("/profile", json={"benefits_answered": True})
        after = listed(client_b)
    assert [i["id"] for i in after] == ["c1"]
    assert after[0]["title"] == SONY
    assert after[0]["last_result"] == before[0]["last_result"]
    assert after[0]["about"] is None


def test_a_failing_turn_still_leaves_the_conversation_listed(tmp_path: Path) -> None:
    app = create_app(make_settings(tmp_path), RaisingChatModel(), "demo", now_fn=FakeClock())
    with TestClient(app) as client:
        post(client, "my secret wish")
        (item,) = listed(client)
    assert item["title"] == "my secret wish"
    assert item["last_result"] is None


def test_the_log_of_a_turn_never_holds_the_title(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    app = create_app(make_settings(tmp_path), RaisingChatModel(), "demo", now_fn=FakeClock())
    with TestClient(app) as client:
        post(client, "my secret wish")
        listed(client)
    assert caplog.records
    assert "my secret wish" not in caplog.text


def test_a_fresh_app_lists_nothing(tmp_path: Path) -> None:
    with make_client(make_settings(tmp_path), FakeClock()) as client:
        assert client.get("/conversations").json() == {"conversations": []}
