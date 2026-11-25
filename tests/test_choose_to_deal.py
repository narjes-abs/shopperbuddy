"""Choose → deal handoff: "This one" on a list tile, Buddy's confirm, then a deal search in the same chat."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from test_streamlit_app import page_text, run_app

NEED = "Headphones for flights under €300"


def listed(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    httpx.put(f"{api_url}/profile", json={"benefits_answered": True}).raise_for_status()
    return run_app(api_url, monkeypatch).chat_input[0].set_value(NEED).run()


def button(at: AppTest, key: str) -> Any:
    return next(b for b in at.button if b.key == key)


def picks(at: AppTest) -> list[Any]:
    return [b for b in at.button if str(b.key).startswith("pick-m")]


def first_pick(at: AppTest) -> tuple[AppTest, str]:
    tiles = [b for b in at.button if str(b.key).startswith("tile-")]
    name = str(tiles[0].label).removeprefix("Open ")
    return picks(at)[0].click().run(), name


def test_each_tile_of_the_newest_list_has_this_one(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = listed(api_url, monkeypatch)
    assert len(picks(at)) == 4 and all(b.label == "This one" for b in picks(at))


def test_this_one_shows_the_confirm_with_two_choices(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at, name = first_pick(listed(api_url, monkeypatch))
    assert f"Go with {name}?" in page_text(at)
    assert [button(at, k).label for k in ("pick-yes", "pick-no")] == ["Yes, find the **best deal**", "Keep looking"]


def test_yes_runs_the_deal_search_for_that_product_in_the_same_chat(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at, name = first_pick(listed(api_url, monkeypatch))
    chat = at.query_params["c"]
    at = button(at, "pick-yes").click().run()
    assert at.query_params["c"] == chat
    texts = [m["text"] for m in httpx.get(f"{api_url}/conversations/{chat}").json()["messages"] if m["role"] == "shopper"]
    assert texts == [NEED, f"Find the best deal for {name}"]
    assert "Total cost" in page_text(at) and name in page_text(at)
    assert not [b for b in at.button if b.key == "pick-yes"]


def test_keep_looking_sends_nothing_and_keeps_the_list(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at, _ = first_pick(listed(api_url, monkeypatch))
    chat = at.query_params["c"]
    before = httpx.get(f"{api_url}/conversations/{chat}").json()["messages"]
    at = button(at, "pick-no").click().run()
    assert httpx.get(f"{api_url}/conversations/{chat}").json()["messages"] == before
    assert not [b for b in at.button if b.key == "pick-yes"] and len(picks(at)) == 4


def test_a_waiting_pick_leads_the_home_suggestions(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at, name = first_pick(listed(api_url, monkeypatch))
    home = button(at, "tab-home").click().run()
    chips = [str(b.label) for b in home.button if str(b.key).startswith("chip-")]
    assert chips == [f"Find the **best deal** for {name}", "Help me **choose a product** …"]
