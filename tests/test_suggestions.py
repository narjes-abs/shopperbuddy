"""Home suggestions: one general starter per capability (`GET /suggestions`). A tap fills the ask bar."""

from __future__ import annotations

import httpx
from conftest import api_url  # noqa: F401  (fixture)

from shopperbuddy.suggestions import SUGGESTIONS


def test_two_starters_one_per_capability_with_the_capability_in_bold() -> None:
    assert [s.id for s in SUGGESTIONS] == ["choose", "deal"]
    assert [s.label for s in SUGGESTIONS] == ["Help me **choose a product** …", "Find the **best deal** for …"]
    assert all(s.text.endswith(" ") for s in SUGGESTIONS)


def test_endpoint_returns_the_starters(api_url: str) -> None:  # noqa: F811
    body = httpx.get(f"{api_url}/suggestions").json()["suggestions"]
    assert [s["text"] for s in body] == ["Help me choose ", "Find the best deal for "]
    assert all(set(s) == {"id", "label", "text"} for s in body)
