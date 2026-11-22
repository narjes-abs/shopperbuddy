"""The mascot module: one enum in, drawing out. Callers never touch classes or SVG."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

import pytest

import mascot
from mascot import MascotState

ASSETS = Path(mascot.__file__).parent
SPEC_ORDER = [
    "greet", "idle", "sleep", "listening", "thinking", "searching", "talking",
    "asking", "comparing", "overbudget", "deal", "saved", "celebrate", "oops",
]


def test_states_are_the_fourteen_spec_ids_in_order_each_with_a_label() -> None:
    assert [s.value for s in MascotState] == SPEC_ORDER
    assert set(mascot.LABELS) == set(MascotState)
    assert all(mascot.LABELS[s].startswith("Buddy ") for s in MascotState)
    assert mascot.LABELS[MascotState.FOUND_DEAL] == "Buddy found a deal"


def test_timings_live_in_the_module() -> None:
    assert mascot.SEARCH_AFTER_MS == 1200
    assert mascot.SLEEP_AFTER_MS == 60000
    assert mascot.ONE_SHOT_MS == {
        MascotState.GREET: 2400, MascotState.COMPARING: 3600, MascotState.OVER_BUDGET: 1800,
        MascotState.FOUND_DEAL: 2200, MascotState.SAVED: 2600, MascotState.CELEBRATE: 3200,
    }


@pytest.mark.parametrize("state", list(MascotState))
def test_every_state_renders_with_its_class_role_and_label(state: MascotState) -> None:
    svg = mascot.render(state, 40)

    assert f'class="gb gb--{state.value}"' in svg
    assert 'role="img"' in svg
    assert f'aria-label="{mascot.LABELS[state]}"' in svg
    assert 'width="40"' in svg and 'height="40"' in svg
    assert "\n" not in svg  # one line, so st.markdown cannot turn it into a code block


def test_unknown_state_falls_back_to_idle() -> None:
    assert mascot.coerce("bogus") is MascotState.IDLE
    assert mascot.coerce(None) is MascotState.IDLE
    assert mascot.coerce("deal") is MascotState.FOUND_DEAL
    assert 'class="gb gb--idle"' in mascot.render("bogus", 40)


def test_decorative_copy_is_hidden_from_screen_readers() -> None:
    svg = mascot.render(MascotState.IDLE, 32, decorative=True)

    assert 'aria-hidden="true"' in svg
    assert "aria-label" not in svg and 'role="img"' not in svg


def test_live_copy_is_marked_for_the_runtime() -> None:
    assert "data-gb-live" in mascot.render(MascotState.IDLE, 32, live=True)
    assert "data-gb-live" not in mascot.render(MascotState.IDLE, 32)


def test_badge_text_is_blank_by_default_and_escaped_when_given() -> None:
    assert "€41" not in mascot.render(MascotState.SAVED, 40)
    svg = mascot.render(MascotState.SAVED, 40, badge="+€31<b>")
    assert "+€31&lt;b&gt;</text>" in svg


def test_css_covers_every_state_and_reduced_motion() -> None:
    css = mascot.page_css()

    for state in MascotState:
        assert f".gb--{state.value}" in css
    assert "prefers-reduced-motion" in css


def test_svg_asset_hides_optional_parts_and_loads_nothing() -> None:
    svg = (ASSETS / "buddy.svg").read_text(encoding="utf-8")

    assert sum("gb-x" in line for line in svg.splitlines()) >= 40
    for banned in ("<script", 'href="http', "<image"):
        assert banned not in svg


def _decoded(uri: str) -> str:
    prefix = "data:image/svg+xml;utf8,"
    assert uri.startswith(prefix)
    return unquote(uri[len(prefix) :])


def test_data_uri_is_self_contained_with_light_and_dark_text_colour() -> None:
    svg = _decoded(mascot.data_uri(MascotState.FOUND_DEAL))

    assert 'class="gb gb--deal"' in svg
    assert 'xmlns="http://www.w3.org/2000/svg"' in svg
    used = set(re.findall(r"var\((--[a-z0-9-]+)", svg))
    defined = set(re.findall(r"(--[a-z0-9-]+)\s*:", svg))
    assert used <= defined
    assert re.search(r"--sb-mascot-body:\s*#a8ecbf", svg)
    light, dark = svg.split("@media (prefers-color-scheme: dark)", 1)
    assert re.search(r"--sb-fg:\s*#17302a", light)
    assert re.search(r"--sb-fg:\s*#e3f1ec", dark.split("}", 2)[0] + "}")


@pytest.mark.parametrize("state", list(MascotState))
def test_data_uri_is_well_formed_xml(state: MascotState) -> None:
    # An <img> parses SVG as XML: one stray "<" or "&" shows a broken image.
    root = ElementTree.fromstring(_decoded(mascot.data_uri(state, badge="+€5 & more")))
    assert root.tag == "{http://www.w3.org/2000/svg}svg"


def test_runtime_installs_the_controller_with_the_module_timings() -> None:
    page = mascot.runtime_html(MascotState.GREET)

    assert page.startswith("<script>") and page.endswith("</script>")
    assert page.count("</script>") == 1
    assert "createController" in page
    assert '"searchAfterMs": 1200' in page and '"sleepAfterMs": 60000' in page
    assert '"deal": 2200' in page and '"Buddy found a deal"' in page
    assert '.set(["greet"])' in page or '.set(["idle", "greet"])' in page


# Every face part the drawing may hold: all friendly (owner rule, 2026-11-22).
FRIENDLY_PARTS = {
    "gb-brow-focus", "gb-brow-happy", "gb-brow-high", "gb-brow-neutral", "gb-brow-sad", "gb-brow-sly",
    "gb-eyes-closed", "gb-eyes-happy", "gb-eyes-open", "gb-eyes-shock", "gb-eyes-wink",
    "gb-mouth-line", "gb-mouth-o", "gb-mouth-omega", "gb-mouth-open", "gb-mouth-side",
    "gb-mouth-small", "gb-mouth-smile", "gb-mouth-smirk", "gb-mouth-talk", "gb-mouth-wavy",
    "gb-p-cap", "gb-p-ching", "gb-p-cloud", "gb-p-coindrop", "gb-p-confetti", "gb-p-fire",
    "gb-p-glass", "gb-p-hat", "gb-p-heart", "gb-p-hi", "gb-p-party", "gb-p-plus", "gb-p-q",
    "gb-p-seesaw", "gb-p-shock", "gb-p-sniff", "gb-p-sound", "gb-p-spark", "gb-p-sweat",
    "gb-p-talk", "gb-p-tear", "gb-p-think", "gb-p-tumble", "gb-p-zzz",
}
PART = re.compile(r"gb-(?:eyes|brow|mouth|p)-[a-z]+")


def _shown_parts(state: str) -> str:
    css = mascot.page_css()
    rule = re.search(rf"^\.gb--{state}\s+:is\(([^)]*)\)", css, re.MULTILINE)
    assert rule, state
    return rule.group(1)


def test_the_enum_is_exactly_the_friendly_list() -> None:
    assert {s.name for s in MascotState} == {
        "GREET", "IDLE", "SLEEP", "LISTENING", "THINKING", "SEARCHING", "TALKING",
        "ASKING", "COMPARING", "OVER_BUDGET", "FOUND_DEAL", "SAVED", "CELEBRATE", "OOPS",
    }


def test_the_drawing_and_css_hold_only_friendly_parts() -> None:
    svg = (ASSETS / "buddy.svg").read_text(encoding="utf-8")
    assert set(PART.findall(svg)) == FRIENDLY_PARTS
    assert set(PART.findall(mascot.page_css())) <= FRIENDLY_PARTS
    for state in MascotState:
        assert set(PART.findall(_shown_parts(state.value))) <= FRIENDLY_PARTS


def test_idle_rests_with_a_soft_smile() -> None:
    assert set(PART.findall(_shown_parts("idle"))) == {
        "gb-brow-neutral", "gb-eyes-open", "gb-mouth-smile",
    }
    assert ".gb--idle .gb-leg-r" not in mascot.page_css()  # no impatient hoof tap


def test_over_budget_is_a_kind_oh() -> None:
    shown = _shown_parts("overbudget")
    assert "gb-eyes-shock" in shown and "gb-mouth-o" in shown and "gb-p-sweat" in shown
    assert mascot.LABELS[MascotState.OVER_BUDGET] == "Buddy is surprised by the price"


@pytest.mark.parametrize(
    ("rest", "expected"),
    [
        (MascotState.IDLE, '["idle", "greet"]'),
        (MascotState.ASKING, '["asking", "greet"]'),
        (MascotState.FOUND_DEAL, '["idle", "greet"]'),  # a one-shot is no resting state
        (MascotState.GREET, '["idle", "greet"]'),
        ("bogus", '["idle", "greet"]'),
    ],
)
def test_opening_the_app_greets_once_then_rests(rest: MascotState | str, expected: str) -> None:
    assert f".set({expected})" in mascot.runtime_html(rest)


@pytest.mark.parametrize(
    "page",
    [mascot.runtime_html(MascotState.GREET), mascot.feed_html(1, ["deal"], badge="<b>+€5</b>")],
)
def test_scripts_survive_the_page_sanitizer(page: str) -> None:
    # Streamlit's DOMPurify drops a script whose text has "<" before a letter, "/" or "!".
    body = page.removeprefix("<script>").removesuffix("</script>")
    assert not re.search(r"<[/\w!]", body)


def test_feed_passes_only_known_state_names_and_a_safe_badge() -> None:
    feed = mascot.feed_html(7, [MascotState.FOUND_DEAL, "bogus"], badge="</script><b>")

    assert 'window.__buddy.feed(7, ["deal", "idle"], ' in feed
    assert feed.count("</script>") == 1


def test_only_a_live_data_uri_is_marked_for_the_runtime() -> None:
    assert "data-gb-live" in _decoded(mascot.data_uri(MascotState.THINKING, live=True))
    assert "data-gb-live" not in _decoded(mascot.data_uri(MascotState.THINKING))


def test_data_uri_falls_back_to_idle_and_carries_the_badge() -> None:
    assert 'class="gb gb--idle"' in _decoded(mascot.data_uri("nope"))
    assert "+€31</text>" in _decoded(mascot.data_uri(MascotState.SAVED, badge="+€31"))
