"""Assumption mode at the ask bar (UX 05): the mapping, and the control through AppTest."""

from __future__ import annotations

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from assumption import BALANCED, JUST_PICK, level_for, mode_for
from test_streamlit_app import SONY, button_labels, click, page_text, run_app

BALANCED_LINE = "I ask when the answer changes your total."
PICK_LINE = "I skip questions and use only the discounts you saved."
STUDENT = "I have a student discount"


def control_label(at: AppTest) -> str:
    popover = next(p for p in at.get("popover") if p.key == "assumption-mode")
    return str(popover.proto.popover.label)


def level(api_url: str) -> int:
    return int(httpx.get(f"{api_url}/profile").json()["assumption_level"])


@pytest.mark.parametrize(("stored", "mode"), [(1, BALANCED), (2, BALANCED), (3, BALANCED), (4, JUST_PICK), (5, JUST_PICK)])
def test_levels_map_to_the_two_modes(stored: int, mode: str) -> None:
    assert mode_for(stored) == mode


def test_choosing_a_mode_stores_3_or_5() -> None:
    assert level_for(BALANCED) == 3
    assert level_for(JUST_PICK) == 5


def test_a_fresh_profile_shows_balanced_on_home_and_in_a_conversation(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    assert not at.exception
    assert control_label(at) == "Balanced ⌄"
    at = at.chat_input[0].set_value("hello").run()
    assert control_label(at) == "Balanced ⌄"


def test_the_popover_shows_both_explanation_lines(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    captions = [str(c.value) for c in at.caption]
    assert BALANCED_LINE in captions and PICK_LINE in captions
    assert {"Balanced", "Just pick"} <= set(button_labels(at))


def test_just_pick_saves_5_and_skips_the_discount_question(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(run_app(api_url, monkeypatch), "Just pick")
    assert level(api_url) == 5
    assert control_label(at) == "Just pick ⌄"
    at = run_app(api_url, monkeypatch).chat_input[0].set_value(SONY).run()
    assert 'class="sb-total"' in page_text(at)
    assert STUDENT not in button_labels(at)


def test_balanced_saves_3_and_asks_the_discount_question_again(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(run_app(api_url, monkeypatch), "Just pick")
    at = click(at, "Balanced")
    assert level(api_url) == 3
    assert control_label(at) == "Balanced ⌄"
    at = run_app(api_url, monkeypatch).chat_input[0].set_value(SONY).run()
    assert STUDENT in button_labels(at) and "No discounts" in button_labels(at)


@pytest.mark.parametrize("stored", [1, 4])
def test_the_control_shows_the_mode_of_a_stored_level(
    api_url: str, monkeypatch: pytest.MonkeyPatch, stored: int
) -> None:
    httpx.put(f"{api_url}/profile", json={"assumption_level": stored}).raise_for_status()
    expected = "Balanced ⌄" if stored <= 3 else "Just pick ⌄"
    assert control_label(run_app(api_url, monkeypatch)) == expected
