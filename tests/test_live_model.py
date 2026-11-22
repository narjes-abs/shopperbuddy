"""Opt-in live-model suite: the main conversations against the real model through OpenRouter.

Skipped by default (marker `live` plus the env switch, see `live_support`). Run it with:

    SHOPPERBUDDY_LIVE=1 uv run pytest -q -m live

It checks behaviour, not wording: the card carries the numbers (from code), the reply invents no
price, a deal shows its arrival date, a list only holds catalog products, no match is honest.
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from live_support import has_arrival_date, invented_prices, live_skip_reason
from test_api import parse_sse

from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import make_chat_model
from shopperbuddy.config import load_settings

load_dotenv(Path.cwd() / ".env")
_REASON = live_skip_reason(os.environ)
pytestmark = [pytest.mark.live, pytest.mark.skipif(_REASON is not None, reason=_REASON or "")]


class Turn:
    """One answered message: the cards and the text the shopper would see."""

    def __init__(self, events: list[tuple[str, Any]]) -> None:
        self.cards = [d for n, d in events if n == "result"]
        self.text = "".join(d["text"] for n, d in events if n == "token")

    def card(self, kind: str) -> dict[str, Any] | None:
        return next((c for c in self.cards if c["type"] == kind), None)


@pytest.fixture
def client(tmp_path: Path) -> Any:
    settings = load_settings()
    settings = replace(
        settings, threads_path=tmp_path / "threads.sqlite", app_path=tmp_path / "app.sqlite"
    )
    catalog = load_catalog()
    model, kind = make_chat_model(settings, catalog)
    assert kind == "openrouter"
    with TestClient(create_app(settings, model, kind)) as c:
        c.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        yield c


def say(client: TestClient, text: str) -> Turn:
    response = client.post("/conversations/live/messages", json={"text": text})
    return Turn(parse_sse(response.text))


def test_deal_search_gives_the_total_from_code_and_invents_no_price(client: TestClient) -> None:
    turn = say(client, "Best price for Sony WH-1000XM5")
    deal = turn.card("deal")
    assert deal is not None
    assert deal["best"]["total_cost"] == "268.99"  # Sony at AudioHub, worked out by hand
    assert has_arrival_date(deal)
    assert invented_prices(turn.text, deal) == []


def test_discovery_lists_only_catalog_products_with_a_reason(client: TestClient) -> None:
    turn = say(client, "Headphones for flights under €300")
    compare = turn.card("compare")
    assert compare is not None
    known = {p.id for p in load_catalog().products}
    assert compare["items"] and all(i["product"]["id"] in known for i in compare["items"])
    assert all(i["reason"] for i in compare["items"])
    assert invented_prices(turn.text, compare) == []


def test_unknown_product_is_an_honest_no_match(client: TestClient) -> None:
    turn = say(client, "Best price for a Zorblax 9000")
    assert turn.card("deal") is None and turn.card("compare") is None
    assert invented_prices(turn.text, {}) == []
