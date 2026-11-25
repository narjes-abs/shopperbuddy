"""The demo seeder (scripts/seed_demo.py) against a test API: real chats, and twice is the same as once."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import seed_demo
from fastapi.testclient import TestClient
from test_api import make_settings

from shopperbuddy.api import create_app


def state(client: TestClient) -> dict[str, Any]:
    """What the shopper sees: profile, chats with their messages, memories."""
    chats = client.get("/conversations", params={"limit": 50}).json()["conversations"]
    return {
        "profile": client.get("/profile").json(),
        "chats": sorted(
            (c["id"], c["title"], str(c["last_result"]),
             [(m["role"], m["text"], (m["card"] or {}).get("type")) for m in
              client.get(f"/conversations/{c['id']}").json()["messages"]])
            for c in chats
        ),
        "memories": client.get("/memories").json()["items"],
    }


def test_seeding_twice_gives_the_same_state_and_real_cards(tmp_path: Path) -> None:
    with TestClient(create_app(make_settings(tmp_path))) as client:
        first = seed_demo.seed(client)
        once = state(client)
        second = seed_demo.seed(client)
        assert state(client) == once
        assert all("already there" in line for line in second.done)
        assert any("memories" in line for line in first.skipped)

    profile = once["profile"]
    assert profile["display_name"] == "Alex"
    assert (profile["country"], profile["currency"], profile["assumption_level"]) == ("DE", "EUR", 3)
    assert profile["memberships"] == ["PAYBACK", "Amazon Prime"]
    chats = {cid: (title, cards) for cid, title, _, cards in once["chats"]}
    assert set(chats) == {seed_demo.TAG + slug for slug in seed_demo.CHATS}
    assert chats["seed-demo-sennheiser"][0] == "Best price for Sennheiser Momentum 4"
    assert "deal" in [card for _, _, card in chats["seed-demo-sennheiser"][1]]
    shoes = [card for _, _, card in chats["seed-demo-running-shoes"][1]]
    assert shoes.index("compare") < shoes.index("deal")  # a Discovery list, then the pick's deal
    assert all("question" not in [card for _, _, card in cards] for _, cards in chats.values())


def test_reset_takes_out_only_what_was_seeded(tmp_path: Path) -> None:
    with TestClient(create_app(make_settings(tmp_path))) as client:
        client.put("/profile", json={"bank_providers": ["My Bank"]})
        seed_demo.seed(client)
        seed_demo.seed(client, reset_only=True)
        profile = client.get("/profile").json()
    assert profile["bank_providers"] == ["My Bank"]
    assert profile["memberships"] == [] and profile["contracts"] == []
    assert profile["display_name"] is None
    assert profile["held_benefit_ids"] == []
