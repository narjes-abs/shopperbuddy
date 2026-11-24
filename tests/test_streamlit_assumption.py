"""Assumption mode at the ask bar (UX 05): the mapping, and the control through AppTest."""

from __future__ import annotations

import httpx
import pytest
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1.element_tree import SelectSlider

from assumption import ASK_MORE, BALANCED, FACE, JUST_PICK, LINES, level_for, mode_for
from test_streamlit_app import SONY, button_labels, page_text, run_app

ASK_LINE = "I check with you before I save anything I'm not sure of."
BALANCED_LINE = "I ask when I'm unsure or when it changes your total."
PICK_LINE = "I rarely ask and use only the discounts you saved."
STUDENT = "I have a student discount"


def control_label(at: AppTest) -> str:
    popover = next(p for p in at.get("popover") if p.key == "assumption-mode")
    return str(popover.proto.popover.label)


def slider(at: AppTest) -> SelectSlider[str]:
    return next(s for s in at.select_slider if list(s.options) == list(LINES))


def choose(at: AppTest, mode: str) -> AppTest:
    result: AppTest = slider(at).set_value(mode).run()
    return result


def level(api_url: str) -> int:
    return int(httpx.get(f"{api_url}/profile").json()["assumption_level"])


@pytest.mark.parametrize(("stored", "mode"), [(1, ASK_MORE), (2, ASK_MORE), (3, BALANCED), (4, JUST_PICK), (5, JUST_PICK)])
def test_levels_map_to_the_three_modes(stored: int, mode: str) -> None:
    assert mode_for(stored) == mode


def test_choosing_a_mode_stores_1_3_or_5() -> None:
    assert level_for(ASK_MORE) == 1
    assert level_for(BALANCED) == 3
    assert level_for(JUST_PICK) == 5


def test_a_fresh_profile_shows_balanced_on_home_and_in_a_conversation(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    assert not at.exception
    assert control_label(at) == f"{FACE} ⌄" and slider(at).value == "Balanced"
    at = at.chat_input[0].set_value("hello").run()
    assert control_label(at) == f"{FACE} ⌄" and slider(at).value == "Balanced"


def test_the_popover_holds_a_three_stop_slider_titled_by_the_chosen_stops_line(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    assert list(slider(at).options) == [ASK_MORE, BALANCED, JUST_PICK]
    assert slider(at).value == BALANCED
    assert slider(at).label == BALANCED_LINE  # the chosen stop's line sits above the slider
    assert not {ASK_LINE, BALANCED_LINE, PICK_LINE} & {str(c.value) for c in at.caption}
    assert not {ASK_MORE, BALANCED, JUST_PICK} & set(button_labels(at))
    at = choose(at, JUST_PICK)
    assert slider(at).label == PICK_LINE


def test_just_pick_saves_5_and_skips_the_discount_question(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = choose(run_app(api_url, monkeypatch), JUST_PICK)
    assert level(api_url) == 5
    assert control_label(at) == f"{FACE} ⌄" and slider(at).value == "Just pick"
    at = run_app(api_url, monkeypatch).chat_input[0].set_value(SONY).run()
    assert 'class="sb-total"' in page_text(at)
    assert STUDENT not in button_labels(at) and "No discounts" not in button_labels(at)


def test_balanced_saves_3_and_asks_the_discount_question_again(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = choose(run_app(api_url, monkeypatch), JUST_PICK)
    at = choose(at, BALANCED)
    assert level(api_url) == 3
    assert control_label(at) == f"{FACE} ⌄" and slider(at).value == "Balanced"
    at = run_app(api_url, monkeypatch).chat_input[0].set_value(SONY).run()
    assert STUDENT in button_labels(at) and "No discounts" in button_labels(at)


def test_ask_me_more_saves_1(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = choose(run_app(api_url, monkeypatch), ASK_MORE)
    assert level(api_url) == 1
    assert control_label(at) == f"{FACE} ⌄" and slider(at).value == "Ask me more"


@pytest.mark.parametrize("stored", [1, 4])
def test_the_control_shows_the_mode_of_a_stored_level(
    api_url: str, monkeypatch: pytest.MonkeyPatch, stored: int
) -> None:
    httpx.put(f"{api_url}/profile", json={"assumption_level": stored}).raise_for_status()
    expected = ASK_MORE if stored == 1 else JUST_PICK
    at = run_app(api_url, monkeypatch)
    assert control_label(at) == f"{FACE} ⌄"
    assert slider(at).value == expected
